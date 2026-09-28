"""集成外部的一些工具"""
from langchain_core.tools import tool
from zai import ZhipuAiClient

from utils.envUtils import BIGMODEL_KEY


@tool(description="Web搜索工具,用于从网络上搜索相关信息,并返回字符串信息")
def web_search(query: str) -> str:
    """Web搜索工具,用于从网络上搜索相关信息并生成答案

    Args:
         query: 用户查询

    Return:
        从网络上搜索相关信息生成的总结
    """
    client = ZhipuAiClient(api_key=BIGMODEL_KEY)
    response = client.web_search.web_search(
        search_engine="search_std",
        search_query=query,
        count=4,  # 返回结果的条数，范围1-50，默认10
        search_domain_filter="www.baidu.com",  # 只访问指定域名的内容
        search_recency_filter="noLimit",  # 搜索指定日期范围内的内容
        content_size="medium"  # 控制网页摘要的字数，默认medium
    )
    # print(response)
    return response


if __name__ == "__main__":
    print(web_search("广州夏天吃什么美食?"))