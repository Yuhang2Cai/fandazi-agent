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

def response_node(state: QueryState, writer: StreamWriter):
    logger.info("开始执行response_node节点")

    messages = state["messages"]
    query = state["query"]
    context = state.get("context", "")

    full_text = ""
    for token, meta in response_agent.stream(
            {
                "messages": [
                    SystemMessage(content=context),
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
