from time import sleep

from langgraph.checkpoint.memory import MemorySaver
from langgraph.constants import START, END
from langgraph.graph import StateGraph
from states.QueryState import QueryState

from node.base_node.response_node import response_node
from node.base_node.ChatNode import chat_node
from node.base_node.FixedResponseNode import fixed_response_node
from node.base_node.intentRouterNode import router_node
from node.base_node.SummaryNode import summary_node

from graph.sub_graph import sub_graph


#构建图
builder = StateGraph(QueryState)
#添加节点
builder.add_node("routerNode", router_node)
builder.add_node("summary_node",summary_node)
builder.add_node("ChatNode", chat_node)
builder.add_node("sub_graph",sub_graph)
builder.add_node("FixedResponseNode", fixed_response_node)
builder.add_node("response_node",response_node)


# 添加边
builder.add_edge(START,"summary_node")
builder.add_edge("summary_node","routerNode")

builder.add_edge("sub_graph","response_node")

builder.add_edge("ChatNode",END)
builder.add_edge("FixedResponseNode",END)
builder.add_edge("response_node",END)


#增加缓存
memory = MemorySaver()

main_graph = builder.compile(checkpointer=memory)



if __name__ == "__main__":
    config = {"configurable": {"thread_id": "user_123"}}

    for i in range(10):
        query = input("\n请输入问题(exit退出)：")
        if query == "exit":
            break

        query_state = QueryState(user_id="123", query=query, messages=[], current_intent=None)

        # 1. 定义一个变量来承接最后的状态快照
        current_full_state = None

        for mode, event in main_graph.stream(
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
        # print("\n" + "=" * 20)
        # if current_full_state:
        #     print(f"当前用户ID: {current_full_state.get('user_id')}")
        #     print(f"当前判定意图ID: {current_full_state.get('current_intent')}")
        #     print(f"消息列表: {current_full_state.get('messages', [])}")
        #     # 如果想看完整的状态字典
        #     # print("完整State字典:", current_full_state)
        # print("=" * 20 + "\n")

