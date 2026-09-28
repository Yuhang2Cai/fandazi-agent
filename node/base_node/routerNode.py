"""用于意图识别的路由节点"""
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from utils.logger_handler import logger
from states.QueryState import QueryState
from node.llm.graph_llms import router_chain



def router_node(query_state: QueryState) -> Command[QueryState]:
    """路由节点"""
    logger.info("开始执行router_node节点")
    query = query_state["query"]

    #判断用户的意图
    res = router_chain.invoke({"user_query": query})
    #0,1,2分别表示ChatNode, Agent_as_tool, FixedResponseNode

    current_intent = int(res.content.strip())
    if current_intent == 0:
        logger.info("路由到ChatNode")
        return Command(
            update={
                "current_intent": current_intent,
                "messages": [HumanMessage(content=query)]
            },
            goto="ChatNode"
        )
    elif current_intent == 1:
        logger.info("路由到sub_graph")
        return Command(
            update={
                "current_intent": current_intent,
            },
            goto="sub_graph"
        )
    elif current_intent == 2:
        logger.info("路由到FixedResponseNode")
        return Command(
            update={
                "current_intent": current_intent,
            },
            goto="FixedResponseNode"
        )






if __name__ == "__main__":
    query_state = QueryState(user_id="123", query="你看看我的订单怎么样了", messages=[], current_intent=None)
    router_node(query_state)

    query_state = QueryState(user_id="123", query="你是谁", messages=[], current_intent=None)
    router_node(query_state)

    query_state = QueryState(user_id="123", query="今天会下雨吗", messages=[], current_intent=None)
    router_node(query_state)