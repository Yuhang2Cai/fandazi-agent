from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_openai import ChatOpenAI

from utils.envUtils import QWEN_NAME, QWEN_KEY, QWEN_URL
from node.prompts.summary_prompt import summary_prompt
summary_llm = ChatOpenAI(
    model = QWEN_NAME,
    temperature=0.8,
    openai_api_key=QWEN_KEY,
    openai_api_base=QWEN_URL
)

prompt = PromptTemplate.from_template(summary_prompt)


summary_chain = prompt | summary_llm | StrOutputParser()
