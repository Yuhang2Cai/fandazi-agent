import json

from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langgraph.types import StreamWriter

from states.QueryState import QueryState
from node.agent.sub_agent.response_agent import response_agent
from utils.logger_handler import logger


def _extract_text_from_msg(msg) -> str:
    if msg is None:
        return ""
    content = getattr(msg, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "".join(parts)
    return ""


def _build_dag_execution_context(state: QueryState) -> str:
    """将已序列化的 DAG 执行结果加入响应上下文，供响应 Agent 汇总事实。"""
    result = state.get("dag_execution_result")
    if not isinstance(result, dict) or result.get("status") != "completed":
        # 失败和等待确认由专用节点处理，普通响应节点只接收完整成功结果。
        return ""
    try:
        # Executor 已检查结果可 JSON 序列化；此处再次保护被外部调用方篡改的状态。
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        logger.warning("DAG 执行结果无法序列化，响应节点将忽略该上下文")
        return ""
    return f"\n已完成的 DAG 工具结果（请据此回答，不要暴露内部任务编号）：\n{payload}\n"

def response_node(state: QueryState, writer: StreamWriter):
    logger.info("开始执行response_node节点")

    messages = state["messages"]
    query = state["query"]
    context = state.get("context", "")
    # 复合请求的工具结果不再依赖临时消息拼接，统一从 DAG 状态读取后交给响应 Agent 汇总。
    context_with_dag = context + _build_dag_execution_context(state)

    full_text = ""
    for token, meta in response_agent.stream(
            {
                "messages": [
                    SystemMessage(content=context_with_dag),
                    HumanMessage(content=query),
                ]
            },
            stream_mode="messages",
    ):
        delta = _extract_text_from_msg(token)
        if delta:
            full_text += delta
            writer({"type": "agent_token", "delta": delta})

    # 如果你希望记录工具阶段，可在这里基于 meta 再发自定义事件
    # writer({"type": "tool_event", "meta": meta})

    return {
        "messages": [AIMessage(content=full_text)],
        "context": context + f"user:{query}\n ai:{full_text}\n\n",
    }
