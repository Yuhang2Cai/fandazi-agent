from langchain_openai import ChatOpenAI
from langchain_community.embeddings import DashScopeEmbeddings

from utils.envUtils import QWEN_NAME, QWEN_KEY, QWEN_URL, EMBEDDING_KEY, EMBEDDING_MODEL

menu_node_llm = ChatOpenAI(
    model = QWEN_NAME,
    temperature=0.2,
    openai_api_key=QWEN_KEY,
    openai_api_base=QWEN_URL
)


order_node_llm = ChatOpenAI(
    model = QWEN_NAME,
    temperature=0.2,
    openai_api_key=QWEN_KEY,
    openai_api_base=QWEN_URL
)

rag_node_llm = ChatOpenAI(
    model=QWEN_NAME,
    temperature=0.2,
    openai_api_key=QWEN_KEY,
    openai_api_base=QWEN_URL
)

rag_node_embedding_model = DashScopeEmbeddings(
    model=EMBEDDING_MODEL,
    dashscope_api_key=EMBEDDING_KEY,
)


response_node_llm = ChatOpenAI(
    model = QWEN_NAME,
    temperature=0.7,
    openai_api_key=QWEN_KEY,
    openai_api_base=QWEN_URL
)