from langchain.agents import create_agent
from langgraph.checkpoint.memory import MemorySaver

from node.llm.main_llm import main_node_llm

from node.prompts.main_agent_node_prompt import supervisor_system_prompt

#增加缓存
memory = MemorySaver()
main_agent = create_agent(
    model=main_node_llm,
    tools=[],
    system_prompt=supervisor_system_prompt,
    # checkpointer=memory
)




if __name__ == "__main__":
    config = {"configurable": {"thread_id": "user_123"}}

    res = main_agent.invoke({
        "messages": [{"role": "user", "content": "能帮我查询一下订单号为'123456'的订单吗"}]
    }, config=config)

    print(res["messages"][-1].content)

    # res = main_agent.invoke({
    #     "messages": [{"role": "user", "content": "123456"}]
    # }, config=config)
    #
    # print("="*20)
    #
    # print(res["messages"][-1].content)

