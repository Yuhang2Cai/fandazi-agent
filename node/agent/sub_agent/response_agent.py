from langchain.agents import create_agent
from node.llm.sub_agent_llm import response_node_llm
from node.prompts.sub_agent_prompt.response_agent_prompt import response_agent_prompt

response_agent = create_agent(
    model=response_node_llm,
    system_prompt=response_agent_prompt,
)








if __name__ == "__main__":
    config = {"configurable": {"thread_id": "user_123"}}
    res = response_agent.invoke({
        "messages": [{"role": "user", "content": "当下热门的菜品有什么?"}]
    }, config=config)
    print(res["messages"][-1].content)

