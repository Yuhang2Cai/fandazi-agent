
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langgraph.types import StreamWriter

from node.agent.chat_agent import chat_agent
from states.QueryState import QueryState


# 创建聊天智能体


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

def chat_node(state: QueryState, writer: StreamWriter):
    query = state["query"]
    context = state.get("context", "")

    full_text = ""
    for token, meta in chat_agent.stream(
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


#invoke调用
# def chat_node(state: QueryState):
#     """聊天节点"""
#     #获取输入状态
#     query = state["query"]
#     messages = state["messages"]
#     context = state.get("context", "")      # 上下文
#
#     # 创建系统消息,传入上下文
#     sys_mes = SystemMessage(content=context)
#     # 调用agent
#     res = chat_agent.invoke({
#         "messages": [
#             sys_mes,
#             {"role": "user", "content": query}
#         ]
#     })
#
#     # 更新state, 将结果添加到messages中
#     user_message = HumanMessage(content=query)
#     ai_message = AIMessage(content=res["messages"][-1].content)
#     messages = [user_message, ai_message]
#
#     #更新上下文
#     context+= f"user:{query}\nai:{res['messages'][-1].content}\n\n"
#
#     return {
#         "messages": messages,
#         "context": context,
#     }
