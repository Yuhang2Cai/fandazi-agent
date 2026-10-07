"""可重建 Chroma 索引：仅存偏好文本与最小元数据，嵌入使用既有 DashScope 配置。"""

import os


class ChromaMemoryIndex:
    """语义候选只提供 memoryId，权威归属、删除和 TTL 始终由 MySQL 再核验。"""

    def __init__(self, embedding, path):
        """本地使用隔离目录，部署可通过 CHROMA_HOST 切换独立服务，不复用旧 RAG 库。"""
        import chromadb
        self.embedding = embedding
        self.client = (chromadb.HttpClient(host=os.environ["CHROMA_HOST"], port=int(os.getenv("CHROMA_PORT", "8000")))
                       if os.getenv("CHROMA_HOST") else chromadb.PersistentClient(path=str(path)))
        self.collection = self.client.get_or_create_collection("agent_preferences_v1", embedding_function=None)

    def upsert(self, row):
        """嵌入失败向上抛出，调用方保留持久补偿；不使用随机向量冒充语义检索。"""
        text = row["key"] + ": " + row["value"]
        vector = self.embedding.embed_documents([text])[0]
        self.collection.upsert(ids=[row["id"]], documents=[text], embeddings=[vector],
            metadatas=[{"userId": row["user_id"], "version": row["version"], "expiresAt": row["expires_at"]}])

    def delete(self, memory_id):
        """索引删除幂等，即使记录已不存在也可确认补偿。"""
        self.collection.delete(ids=[memory_id])

    def search(self, user_id, query, limit):
        """Chroma 先按用户过滤，再由主库复查；不存在集合数据时不调用嵌入。"""
        if not self.collection.count():
            return []
        result = self.collection.query(query_embeddings=[self.embedding.embed_query(query)],
            n_results=limit, where={"userId": user_id}, include=[])
        return result["ids"][0]

    def rebuild(self, store):
        """管理员重建遍历权威库，墓碑/待确认/过期不恢复；失败可再次执行。"""
        from datetime import datetime, timezone
        from sqlalchemy import select
        from memory.service import stamp
        self.client.delete_collection("agent_preferences_v1")
        self.collection = self.client.get_or_create_collection("agent_preferences_v1", embedding_function=None)
        with store.engine.connect() as conn:
            rows = conn.execute(select(store.items).where(store.items.c.status == "confirmed",
                store.items.c.expires_at > stamp(datetime.now(timezone.utc)))).mappings()
            for row in rows:
                self.upsert(dict(row))
