from time import sleep

from langgraph.checkpoint.memory import MemorySaver
from langgraph.constants import START, END
from langgraph.graph import StateGraph
from states.QueryState import QueryState

from node.base_node.intentRouterNode import router_node
from node.base_node.dagPlannerNode import dag_planner_node
from node.base_node.dagExecutorNode import (
    dag_clarification_node,
    dag_confirmation_node,
    dag_executor_node,
    dag_failure_node,
)



def _summary_node_proxy(state: QueryState):
    """延迟导入摘要节点，避免构建主图时立即校验模型配置。"""
    from node.base_node.SummaryNode import summary_node

    return summary_node(state)


def _chat_node_proxy(state: QueryState, writer):
    """延迟导入闲聊 Agent，保持无凭据环境也能构建和测试路由图。"""
    from node.base_node.ChatNode import chat_node

    return chat_node(state, writer)


def _fixed_response_node_proxy(state: QueryState, writer):
    """延迟导入固定回复节点，保持原有流式 writer 注入方式。"""
    from node.base_node.FixedResponseNode import fixed_response_node

    return fixed_response_node(state, writer)


def _sub_graph_proxy(state: QueryState):
    """仅在单意图业务路径被选中时构建并调用既有业务子图。"""
    from graph.sub_graph import sub_graph

    return sub_graph.invoke(state)


def _response_node_proxy(state: QueryState, writer):
    """延迟导入响应 Agent，避免条件路由测试初始化模型客户端。"""
    from node.base_node.response_node import response_node

    return response_node(state, writer)


#构建图
builder = StateGraph(QueryState)
#添加节点
builder.add_node("routerNode", router_node)
builder.add_node("summary_node", _summary_node_proxy)
builder.add_node("ChatNode", _chat_node_proxy)
builder.add_node("sub_graph", _sub_graph_proxy)
builder.add_node("FixedResponseNode", _fixed_response_node_proxy)
builder.add_node("response_node", _response_node_proxy)
builder.add_node("dag_planner_node", dag_planner_node)
builder.add_node("dag_executor_node", dag_executor_node)
builder.add_node("dag_clarification_node", dag_clarification_node)
builder.add_node("dag_confirmation_node", dag_confirmation_node)
builder.add_node("dag_failure_node", dag_failure_node)


# 添加边
builder.add_edge(START,"summary_node")
builder.add_edge("summary_node","routerNode")

builder.add_edge("sub_graph","response_node")

# 只有 Planner 写入已校验计划后才允许执行；二次失败进入固定澄清而不伪装为普通闲聊。
builder.add_conditional_edges(
    "dag_planner_node",
    lambda state: route_after_dag_planner(state),
    {
        "dag_executor_node": "dag_executor_node",
        "dag_clarification_node": "dag_clarification_node",
    },
)

# 执行完成交给响应 Agent 汇总，等待确认和失败走不依赖模型的受控出口。
builder.add_conditional_edges(
    "dag_executor_node",
    lambda state: route_after_dag_execution(state),
    {
        "response_node": "response_node",
        "dag_confirmation_node": "dag_confirmation_node",
        "dag_failure_node": "dag_failure_node",
    },
)

builder.add_edge("ChatNode",END)
builder.add_edge("FixedResponseNode",END)
builder.add_edge("response_node",END)
builder.add_edge("dag_clarification_node", END)
builder.add_edge("dag_confirmation_node", END)
builder.add_edge("dag_failure_node", END)


#增加缓存
memory = MemorySaver()

main_graph = builder.compile(checkpointer=memory)


def route_after_dag_planner(state: QueryState) -> str:
    """根据 Planner 是否写入有效计划，选择执行或受控澄清节点。"""
    return "dag_executor_node" if state.get("dag_plan_valid") is True else "dag_clarification_node"


def route_after_dag_execution(state: QueryState) -> str:
    """按 Executor 汇总状态选择正常响应、确认或失败出口。"""
    result = state.get("dag_execution_result", {})
    status = result.get("status") if isinstance(result, dict) else None
    if status == "completed":
        return "response_node"
    if status == "waiting_confirmation":
        return "dag_confirmation_node"
    return "dag_failure_node"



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

