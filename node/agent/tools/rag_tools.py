from langchain_core.tools import tool

from node.agent.rag.GetSortedDocs import get_sorted_docs
from utils.logger_handler import logger


@tool(description="RAG检索增强生成工具,用户输入问题,该工具会检索到相关文档,并以字符串形式返回")
def rag_tool(mutl_query: str)-> str:
    """RAG检索增强生成工具,用户输入问题,该工具会检索到相关文档,并以字符串形式返回

    Args:
         mutl_query: 用户查询

    Return:
        返回字符串形式的相关文档
    """
    logger.info("开始执行rag_tool工具")
    generated_queries = mutl_query.strip().split('\n')
    # 将空元素过滤掉
    generated_queries = [query.strip('"') for query in generated_queries if query.strip()]

    all_results = get_sorted_docs(generated_queries)
    return all_results