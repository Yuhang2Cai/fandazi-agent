from langchain_openai import ChatOpenAI
from utils.envUtils import QWEN_KEY, QWEN_NAME, QWEN_URL
from node.prompts.router_prompt import router_prompt_template
from langchain_core.prompts import PromptTemplate

router_graph_llms = ChatOpenAI(
    model = QWEN_NAME,
    temperature=0.1,
    openai_api_key=QWEN_KEY,
    openai_api_base=QWEN_URL,
    streaming=True
)

router_prompt = PromptTemplate.from_template(router_prompt_template)


router_chain =router_prompt| router_graph_llms




if __name__ == "__main__":
    response = router_chain.invoke({"user_query":"你看看我的订单怎么样了"})
    print(response.content)
    response = router_chain.invoke({"user_query":"今天有什么热点的美食"})
    print(response.content)
    response = router_chain.invoke({"user_query":"今天天气怎么样?"})
    print(response.content)
    response = router_chain.invoke({"user_query":"现在有什么划算的优惠券吗?"})
    print(response.content)
    response = router_chain.invoke({"user_query": "你是谁？"})
    print(response.content)