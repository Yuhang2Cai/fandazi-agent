from node.agent.tools.mcp_tools import web_search
from node.llm.chat_llm import chat_node_llm
from node.prompts.chat_node_prompt import chat_node_prompt
from langchain.agents import create_agent


chat_agent = create_agent(
    model=chat_node_llm,
    tools=[web_search],
    system_prompt=chat_node_prompt,
)



