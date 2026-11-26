
from langchain.agents import create_agent
from node.agent.tools.api_order_tools import search_orders
from node.llm.sub_agent_llm import order_node_llm
from node.prompts.sub_agent_prompt.order_agent_prompt import order_agent_prompt

order_agent = create_agent(
    model=order_node_llm,
    tools=[search_orders],
    system_prompt=order_agent_prompt,
)













if __name__ == "__main__":
    config = {"configurable": {"thread_id": "user_123"}}
    res = order_agent.invoke({
        "messages": [{"role": "user", "content": "能帮我查询一下订单号为123456的订单吗"}]
    }, config=config)
    print(res["messages"][-1].content)

    # res = order_agent.invoke({
    #     "messages": [{"role": "user", "content": "123456"}]
    # }, config=config)
    # print(res["messages"][-1].content)