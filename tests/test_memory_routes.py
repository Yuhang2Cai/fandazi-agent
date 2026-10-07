"""内部管理 API 的真实 ASGI 测试：JWT归属、版本、敏感确认及非法字段边界。"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from memory.service import MemoryService, MemoryStore
from service.app import create_app
from tests.test_memory_policy import FakeIndex


def test_internal_memory_owner_and_management():
    """测试SQL仅临时内存；API实际走路由和政策，跨用户不能读改删。"""
    secret = "test-only-memory-secret-32-bytes-000"
    manager = MemoryService(MemoryStore(create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)), FakeIndex())
    row = manager.observe("u", "r", "记住喜欢川菜", [dict(key="cuisine", value="川菜", evidence="川菜", stable=True, confidence=1)])[0]
    def headers(owner):
        """测试内部短期身份，不写生产密钥。"""
        return {"Authorization": "Bearer " + jwt.encode({"sub": owner, "exp": datetime.now(timezone.utc) + timedelta(seconds=60)}, secret, algorithm="HS256")}
    with TestClient(create_app(SimpleNamespace(memory=manager), secret)) as client:
        path = "/internal/v1/agent/memories"
        assert client.get(path).status_code == 401
        assert client.get(path, headers=headers("other")).json() == {"items": []}
        assert client.delete(path + "/" + row["id"], headers=headers("other")).status_code == 404
        assert client.put(path + "/" + row["id"], json={"value": "粤菜", "version": 1, "userId": "other"}, headers=headers("u")).status_code == 422
        assert client.put(path + "/" + row["id"], json={"value": "粤菜", "version": 1}, headers=headers("u")).status_code == 200
        assert client.put(path + "/" + row["id"], json={"value": "川菜", "version": 1}, headers=headers("u")).status_code == 409
        assert client.delete(path, headers=headers("u")).json()["deleted"] is True
        assert client.get(path, headers=headers("u")).json() == {"items": []}
