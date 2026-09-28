from node.llm.summary_llm import summary_chain
from states.QueryState import QueryState
from utils.logger_handler import logger


def summary_node(state: QueryState):
    """进行上下文压缩"""
    logger.info("开始执行summary_node节点")

    messages = state["messages"]
    context = state.get("context", "")

    if len(messages) <= 20 and len(context) <= 6000:
        return state

    new_messages = [messages[i] for i in [0, -1, -2, -3, -4, -5]]

    new_context = summary_chain.invoke({"context":context})

    return {
        "messages": new_messages,
        "context": new_context,
    }
