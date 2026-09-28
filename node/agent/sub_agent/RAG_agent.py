from node.agent.tools.mcp_tools import web_search
from node.agent.tools.rag_tools import rag_tool
from langchain.agents import create_agent

from node.llm.sub_agent_llm import rag_node_llm
from node.prompts.sub_agent_prompt.rag_agent_prompt import rag_agent_prompt

rag_agent = create_agent(
    model=rag_node_llm,
    tools=[rag_tool],
    system_prompt=rag_agent_prompt,
)





if __name__ == "__main__":
    config = {"configurable": {"thread_id": "user_123"}}
    res = rag_agent.invoke({
        "messages": [{"role": "user", "content": "我这个订单怎么走售后?"}]
    }, config=config)
    print(res["messages"][-1].content)