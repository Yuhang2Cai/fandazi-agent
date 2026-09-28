from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from states.QueryState import QueryState
from node.agent.main_agent import main_agent
from utils.logger_handler import logger


def main_agent_node(state:QueryState):
    """主Agent节点
    让 LLM 分析当前历史记录，判断还需要调用哪个 Agent
    示例返回：{"next_node": "OrderAgent"} 或 {"next_node": "FINISH"}
    """
    logger.info("开始执行主Agent节点")
    query = state["query"]
    messages_history = state["messages"]

    context = state.get("context", "")

    prompt_messages = [HumanMessage(content=query),SystemMessage(content=context)]
    if context:
        # 将子 Agent 之前的产出作为处理进展传给 Supervisor
        prompt_messages.append(
            AIMessage(content=f"这是之前步骤获取到的处理结果或上下文: {messages_history[-1].content}")
        )
        prompt_messages.append(
            HumanMessage(
                content=f"请根据以上信息判断：当前信息是否已足够回答用户？如果够了输出 FINISH，如果还需要其他数据请继续输出对应节点名。")
        )

    res = main_agent.invoke({
        "messages": prompt_messages
    })

    next_node = res["messages"][-1].content

    return {
        "next_node": next_node
    }



if __name__ == "__main__":
    state = QueryState(user_id="123", query="帮我看看'1234354654561'的订单状态", messages=[], current_intent=None)
    res = main_agent_node(state)
    print( res)
