from langchain_openai import ChatOpenAI

from utils.envUtils import QWEN_NAME, QWEN_KEY, QWEN_URL

main_node_llm = ChatOpenAI(
    model=QWEN_NAME,
    temperature=0.5,
    openai_api_key=QWEN_KEY,
    openai_api_base=QWEN_URL
)