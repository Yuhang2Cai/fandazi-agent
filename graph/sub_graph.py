#构建图
from time import sleep

from langgraph.constants import START, END
from langgraph.graph import StateGraph

from states.QueryState import QueryState
from node.base_node.sub_node.sub_order_node import sub_order_node
from node.base_node.sub_node.sub_menu_node import sub_menu_node
from node.base_node.sub_node.sub_rag_node import sub_rag_node
from node.base_node.sub_node.MainAgentNode import main_agent_node

builder = StateGraph(QueryState)
builder.add_node("sub_order_node", sub_order_node)
builder.add_node("sub_menu_node", sub_menu_node)
builder.add_node("sub_rag_node", sub_rag_node)
builder.add_node("main_agent_node", main_agent_node)


builder.add_edge(START,"main_agent_node")
builder.add_conditional_edges(
    "main_agent_node",
    lambda x: x["next_node"],
    {
        "sub_order_node": "sub_order_node",
        "sub_menu_node": "sub_menu_node",
        "sub_rag_node": "sub_rag_node",
        "FINISH": END
    }
)

# 4. 设置递归回路：子 Agent 执行完后必须回到 Supervisor
builder.add_edge("sub_order_node", "main_agent_node")
builder.add_edge("sub_menu_node", "main_agent_node")
builder.add_edge("sub_rag_node", "main_agent_node")


sub_graph = builder.compile()



if __name__ == "__main__":
    config = {"configurable": {"thread_id": "user_123"}}

    for i in range(10):
        query = input("请输入(exit退出)：")
        if query == "exit":
            break

        query_state = QueryState(user_id="123", query=query, messages=[], current_intent=None)

        # 1. 定义一个变量来承接最后的状态快照
        current_full_state = None

        for mode, event in sub_graph.stream(
                query_state,
                config=config,
                stream_mode=["custom", "values"],
        ):
            if mode == "custom" and event.get("type") == "agent_token":
                print(event["delta"], end="", flush=True)
            sleep(0.02)
            if mode == "values":
                # 2. 每次有状态更新都存下来，循环结束时它就是最终状态
                current_full_state = event

        # 3. 这里的 current_full_state 就是当前的完整 QueryState
        print("\n" + "=" * 20)
        if current_full_state:
            # print(f"当前用户ID: {current_full_state.get('user_id')}")
            # print(f"当前判定意图ID: {current_full_state.get('current_intent')}")
            # print(f"消息列表: {current_full_state.get('messages', [])}")
            # 如果想看完整的状态字典
            print("完整State字典:", current_full_state)
        print("=" * 20 + "\n")


