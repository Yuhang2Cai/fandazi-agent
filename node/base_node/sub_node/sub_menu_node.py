from langchain_core.messages import AIMessage, SystemMessage

from states.QueryState import QueryState
from node.agent.sub_agent.menu_agent import menu_agent
from utils.logger_handler import logger


def sub_menu_node(state: QueryState):
    logger.info("开始执行sub_menu_node节点")

    query = state["query"]
    context = state.get("context", "")

    res = menu_agent.invoke({
        "messages": [
            SystemMessage(content=context),
            {"role": "user", "content": query}
        ]
    })

    new_mes = res["messages"][-1].content

    return {
        "messages": [AIMessage(content=new_mes)],
        "context": context + f"user:{query}\n ai:{new_mes}\n\n",
    }


if __name__ == "__main__":
    query_state = QueryState(user_id="123", query="有什么推荐的菜吗", messages=[], current_intent=None)
    res = sub_menu_node(query_state)
    print(res["messages"])
