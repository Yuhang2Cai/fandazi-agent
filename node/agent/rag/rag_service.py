from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser


from langchain_core.prompts import PromptTemplate

from node.agent.rag.vector_store import VectorStoreService


class RagSummarizeService:
    def __init__(self):
        self.vector_store = VectorStoreService()
        self.retriever = self.vector_store.get_retriever()


    def retriever_docs(self, query: str) -> list[Document]:
        """调用向量检索器,获取相关文档"""
        content_docs = self.retriever.invoke(query)
        return content_docs



if __name__ == '__main__':
    rag_service = RagSummarizeService()
    content_docs = rag_service.retriever_docs("我这个订单怎么走售后?")
    content = ""
    counter = 0
    for doc in content_docs:
        counter += 1
        content += (f"[参考资料{counter}]:\n===============\n"
                    f"参考资料:{doc.page_content}\n|元数据:{doc.metadata}\n===============\n\n")

    print(content)
