import os

from langchain_chroma import Chroma
from langchain_classic.retrievers import ParentDocumentRetriever
from langchain_classic.storage import EncoderBackedStore
from langchain_community.storage import RedisStore
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter,MarkdownHeaderTextSplitter
import json
from langchain_core.load import dumps, loads

from node.llm.sub_agent_llm import rag_node_embedding_model
from utils.configUtils import chroma_config
from utils.file_handler import txt_loader,get_file_md5_hex
from utils.logger_handler import logger
from utils.path_tool import get_abs_path



class VectorStoreService:
    """"
    一个简单的向量存储类，用于存储和检索向量数据。需要实现添加向量和查询相似向量的功能。
    需要有chroma数据库用于向量存储,还需要一个Spliter用于文本分片,
    """

    def __init__(self):
        # 初始化Chroma数据库连接
        persist_directory = get_abs_path(chroma_config["persist_directory"])
        self.vector_store = Chroma(
            collection_name=chroma_config["collection_name"],
            persist_directory=persist_directory,
            embedding_function=rag_node_embedding_model
        )

        self.doc_store = RedisStore(
            redis_url="redis://:123321@localhost:6379",
            namespace="rag:toc_parent_docs:",
            # 使用列表推导式或其他方式处理是不行的，必须在存储器层面处理
        )
        def encode_document(doc: Document) -> str:
            return dumps(doc)

        def decode_document(serialized_doc: str) -> Document:
            return loads(serialized_doc)

        # 将原始的 RedisStore 包装一层，支持映射 Document <-> String
        self.encoded_doc_store = EncoderBackedStore(
            store=self.doc_store,
            key_encoder=str,
            value_serializer=encode_document,
            value_deserializer=decode_document
        )

        # 初始化文本分片器
        self.md_spliter = MarkdownHeaderTextSplitter(
            headers_to_split_on=chroma_config["headers_to_split_on"],
            strip_headers=False # 保留标题文本在内容中
        )

        self.rct_spliter = RecursiveCharacterTextSplitter(
            chunk_size=chroma_config["chunk_size"],
            chunk_overlap=chroma_config["chunk_overlap"],
            separators=chroma_config["separators"],
            length_function=len
        )

        # 4. 组装 ParentDocumentRetriever 检索器  返回的条数还是由k参数决定
        self.retriever = ParentDocumentRetriever(
            vectorstore=self.vector_store,
            docstore=self.encoded_doc_store,
            child_splitter=self.rct_spliter,
            # parent_splitter=self.md_spliter,     # 如果不传此参数，则直接存入完整原文
        )

    def check_ms5_hex(self, md5_for_check: str):
        """检查传入的md5字符串是否已经被处理过了 True:没有被处理;False:被处理过了"""
        md5_file_path = get_abs_path(chroma_config["md5_hex_store"])
        if not os.path.exists(md5_file_path):
            os.makedirs(os.path.dirname(md5_file_path), exist_ok=True)
            open(md5_file_path, 'w', encoding='utf-8').close()
            return False

        with open(md5_file_path, 'r', encoding='utf-8') as f:
            for md5_str in f.readlines():
                md5_str = md5_str.strip()
                if md5_str == md5_for_check:
                    return True
            return False

    def save_md5_hex(self, md5_hex: str):
        """保存md5值"""
        md5_file_path = get_abs_path(chroma_config["md5_hex_store"])
        os.makedirs(os.path.dirname(md5_file_path), exist_ok=True)
        with open(md5_file_path, 'a', encoding='utf-8') as f:
            f.write(md5_hex)
            f.write('\n')

    def get_retriever(self):
        """获取向量检索器"""
        return self.retriever

    # def search_with_scores(self, query: str, k: int = chroma_config["k"]):
    #     """返回文档和相似度分数"""
    #     results = self.retriever.similarity_search_with_score(query, k=k)
    #     return results
    def search_with_scores(self, query: str, k: int = 3):
        """
        手动实现 ParentDocumentRetriever 的带分数搜索。
        返回 [(Document, score)]，其中 Document 是父文档。
        """
        # 1. 直接通过底层的 vector_store 搜索子文档（带有分数）
        sub_docs_with_scores = self.vector_store.similarity_search_with_score(query, k=k)

        results = []
        visited_parent_ids = set()

        for sub_doc, score in sub_docs_with_scores:
            # 2. 这里的 sub_doc 是子块，从 metadata 中提取 parent_id
            # ParentDocumentRetriever 默认将 ID 存储在已配置的键中（通常是 metadata 中）
            parent_id = sub_doc.metadata.get(self.retriever.id_key)

            if parent_id and parent_id not in visited_parent_ids:
                # 3. 去 docstore (Redis/Local) 中提取完整的父文档
                # 这里返回的是一个列表，只需要第一个元素
                parent_doc = self.retriever.docstore.mget([parent_id])[0]

                if parent_doc:
                    # 将父文档与子文档的分数关联，并保留原始元数据
                    results.append((parent_doc, score))
                    visited_parent_ids.add(parent_id)

        return results
    def add_and_save_documents(self, file):
        """添加文档"""

        file_md5_hex = get_file_md5_hex(file)
        def get_file_loader(file):
            """根据文件路径，返回对应的文件加载器"""
            return txt_loader(file)

        # 检查文件是否已经被处理过了
        if self.check_ms5_hex(file_md5_hex):
            logger.warning(f"[加载知识库] 文件{file.name}已经处理过了，跳过")
            return 1

        # 加载文档
        try:
            docs: list[Document] = get_file_loader(file)
            if not docs:
                logger.warning(f"[加载知识库] 文件{file.name}内无有效文本内容，跳过")
                return 2

            # # 分块
            # # #1.0 先使用md_spliter进行分块
            # file.seek(0)
            # fir_docs = self.md_spliter.split_text(file.read())
            # # # #2.0 再使用rct_spliter进行分块
            # split_docs = self.rct_spliter.split_documents(fir_docs)
            # if not split_docs:
            #     logger.warning(f"[加载知识库] 文件{file.name}分片后无有效文本内容，跳过")
            #     return 2
            # # 批量添加到向量数据库
            # if split_docs:
            #     self.vector_store.add_documents(split_docs)
            #     logger.info(f"[加载知识库] 批量添加{len(split_docs)}个压缩后的文档到向量数据库")

            # 1. parent_splitter 切出父块 -> 存入 Redis
            # 2. child_splitter 对每个父块再切子块 -> 存入 Chroma 向量库，并记录 parent_id

            # 读取全文
            file.seek(0)
            content = file.read()
            if isinstance(content, bytes):
                content = content.decode('utf-8')

            if not content.strip():
                logger.warning(f"[加载知识库] 文件{file.name}内无有效内容")
                return 2

            fir_docs = self.md_spliter.split_text(content)

            for doc in fir_docs:
                doc.metadata["source"] = file.name

            # # 3. 封装为 Document 对象
            # full_doc = Document(
            #     page_content=content,
            #     metadata={"source": file.name}
            # )
            self.retriever.add_documents(fir_docs, ids=None)

            #在正确添加文档后，保存文件md5值
            self.save_md5_hex(file_md5_hex)
            logger.info(f"[加载知识库] 文件{file.name}已成功以 Parent-Child 模式导入")
            return 0
        except Exception as e:
            logger.error(f"[加载知识库] 文件{file.name}处理失败,{e}")
            return 3
        finally:
            file.close()

    def get_md_files(self, directory):
        """
        获取指定目录下所有 .md 文件的文件对象。

        :param directory: 目标目录路径
        :return: 包含文件对象的列表
        """
        file_objects = []
        try:
            # 遍历目录
            for root, _, files in os.walk(directory):
                for file in files:
                    if file.endswith(".md"):
                        file_path = os.path.join(root, file)
                        # 打开文件并添加到列表
                        file_objects.append(open(file_path, 'r', encoding='utf-8'))
        except Exception as e:
            logger.error(f"获取文件对象时出错: {e}")
        return file_objects

if __name__ == '__main__':
    # 将数据存入向量数据库
    vs = VectorStoreService()

    # 批量处理MD文件 (已经处理.无需重复处理)
    # MD_files = vs.get_md_files(get_abs_path("node/agent/data"))
    # for file in MD_files:
    #     print(f"文件名:{file.name}开始加载")
    #     vs.add_and_save_documents(file)
    #     print(f"文件名:{file.name}加载完成")

    # file = open(get_abs_path("node/agent/data/03-用户常见问题FAQ.md"), 'r', encoding='utf-8')
    # vs.add_and_save_documents(file)
    # file.close()

    docs = vs.get_retriever().invoke("我这个订单怎么走售后?")
    for doc in docs:
        print(doc.page_content)
        print("*"*20)
        print(doc.metadata)
        print("="*40)
        print("\n")
