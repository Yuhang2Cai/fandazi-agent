from langchain_core.messages import SystemMessage,AIMessage,HumanMessage

from node.agent.sub_agent.RAG_agent import rag_agent
from states.QueryState import QueryState
from utils.logger_handler import logger


def sub_rag_node(state: QueryState):
    logger.info("开始执行sub_rag_node节点")

    query = state["query"]
    context = state.get("context", "")


    res = rag_agent.invoke({
        "messages": [
            SystemMessage(content=context),
            HumanMessage(content=query)
        ]
    })

    new_mes = res["messages"][-1].content

    return {
        "messages": [AIMessage(content=new_mes)],
        "context": context + f"user:{query}\n ai:{new_mes}\n\n",
    }


if __name__ == "__main__":
    query_state = QueryState(user_id="123", query="如何查看我是否对该菜品过敏", messages=[],current_intent=None)

    res = sub_rag_node(query_state)
    print(res["messages"])
