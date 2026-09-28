from langchain.agents import create_agent
from node.agent.tools.api_menu_tools import top_menu,search_menu_by_taste
from node.llm.sub_agent_llm import menu_node_llm
from node.prompts.sub_agent_prompt.menu_agent_prompt import menu_agent_prompt

menu_agent = create_agent(
    model=menu_node_llm,
    tools=[top_menu,search_menu_by_taste],
    system_prompt=menu_agent_prompt,
)








if __name__ == "__main__":
    config = {"configurable": {"thread_id": "user_123"}}
    res = menu_agent.invoke({
        "messages": [{"role": "user", "content": "当下热门的菜品有什么?"}]
    }, config=config)
    print(res["messages"][-1].content)

