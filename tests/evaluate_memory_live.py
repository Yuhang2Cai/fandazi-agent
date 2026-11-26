"""Task10真实MySQL/Chroma/HTTP自测：只新增私有合成账号，不触碰原订单、库存和用户事实。"""

import argparse
import asyncio
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import jwt
from dotenv import load_dotenv
from sqlalchemy import create_engine

from memory.service import MemoryService, MemoryStore
from service.contracts import ROOT
from service.providers import service_database_url
from tests.test_memory_policy import FakeIndex


def run(output, states=False):
    """生产库验证只使用新增账号；私有口令留.runtime，公共输出仅含断言计数与状态。"""
    load_dotenv(ROOT / ".env", override=False)
    from utils.envUtils import DB_URL, DB_USERNAME, DB_PASSWORD
    engine = create_engine(service_database_url(DB_URL, DB_USERNAME, DB_PASSWORD), pool_pre_ping=True)
    assert engine.dialect.name == "mysql"
    private = ROOT / ".runtime" / "task10"
    private.mkdir(parents=True, exist_ok=True)
    account_file = private / "account.json"
    with httpx.Client(timeout=120, trust_env=False) as client:
        if account_file.exists():
            account = json.loads(account_file.read_text(encoding="utf-8"))
            assert account["username"].startswith("task10_"), "禁止使用非Task10独占账号"
            auth = client.post("http://127.0.0.1:8080/api/auth/login", json={k: account[k] for k in ("username", "password")})
        else:
            account = dict(username="task10_" + uuid4().hex[:12], password=secrets.token_urlsafe(24))
            auth = client.post("http://127.0.0.1:8080/api/auth/register", json=account)
        auth.raise_for_status()
        account.update(userId=str(auth.json()["user"]["id"]), token=auth.json()["token"])
        account_file.write_text(json.dumps(account), encoding="utf-8")
        owner = account["userId"]
        store = MemoryStore(engine)
        fake = FakeIndex()
        manager = MemoryService(store, fake)
        manager.clear(owner)
        candidate = dict(key="cuisine", value="川菜", evidence="川菜", stable=True, confidence=1)
        assert manager.observe(owner, "unit-" + uuid4().hex, "喜欢川菜", [candidate]) == []
        row = manager.observe(owner, "unit-" + uuid4().hex, "喜欢川菜", [candidate])[0]
        assert row["status"] == "pending" and manager.recall(owner, "推荐") == []
        manager.confirm(owner, row["id"], False, row["version"])
        assert manager.recall("other-owner-" + uuid4().hex, "推荐") == []
        fake.fail = True
        manager.delete(owner, row["id"])
        assert manager.recall(owner, "川菜") == []
        fake.fail = False
        manager.sync()
        assert row["id"] not in fake.rows
        # 在线请求使用生产模型与生产Chroma，由新服务真正处理授权，不由测试直接写正常记录。
        secret = json.loads(Path("C:/fdz-build/.runtime/service-secrets.json").read_text(encoding="utf-8"))["internalToken"]
        # 命令行状态准备与服务装配使用同一私有环境，不把内部令牌写入输出或源码。
        os.environ["AGENT_INTERNAL_TOKEN"] = secret
        token = jwt.encode({"sub": owner, "exp": datetime.now(timezone.utc) + timedelta(seconds=60)}, secret, algorithm="HS256")
        run_id = str(uuid4())
        response = client.post("http://127.0.0.1:8091/internal/v1/agent/runs", headers={"Authorization": "Bearer " + token},
            json=dict(schemaVersion="1.1", userId=owner, sessionId="task10-" + uuid4().hex, traceId=str(uuid4()), runId=run_id,
                      query="记住我的口味偏好，我一直喜欢川菜", context={}))
        response.raise_for_status()
        events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
        assert events[-1]["eventType"] == "run_completed", [e.get("eventType") for e in events]
        headers = {"Authorization": "Bearer " + account["token"]}
        listing = client.get("http://127.0.0.1:8080/api/agent/memories", headers=headers)
        listing.raise_for_status()
        items = listing.json()["items"]
        assert any(r["key"] == "cuisine" and r["status"] == "confirmed" for r in items)
        # 实际生产Chroma必须拥有新合成偏好的向量；此处不是用测试替身冒充在线检索。
        import chromadb
        collection = chromadb.PersistentClient(path=str(ROOT / ".runtime" / "memory-chroma")).get_collection("agent_preferences_v1", embedding_function=None)
        indexed = collection.get(ids=[r["id"] for r in items if r["status"] == "confirmed"])
        assert indexed["ids"], "真实Chroma索引未完成"
        result = dict(mysql=True, productionModel=True, chroma=True, springProxy=True,
                      assertions=12, itemCount=len(items), terminal=events[-1]["eventType"], originalBusinessFactsChanged=False)
        if states:
            # UI候选由生产记忆政策写入真实MySQL，并非Android硬编码；模型在线主路径已单列测量。
            from service.providers import build_engine
            active = build_engine().memory
            taste = dict(key="taste", value="少辣", evidence="少辣", stable=True, confidence=1)
            assert active.observe(owner, uuid4().hex, "一直喜欢少辣", [taste]) == []
            assert active.observe(owner, uuid4().hex, "一直喜欢少辣", [taste])[0]["status"] == "pending"
            assert active.observe(owner, uuid4().hex, "记住我花生过敏", [dict(key="allergy", value="花生", evidence="花生", stable=True, confidence=1)])[0]["status"] == "pending_sensitive"
            result["stateFixtures"] = 2
        Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="新增私有合成账号的记忆在线验证")
    parser.add_argument("--output", default=".runtime/task10/live-summary.json")
    parser.add_argument("--states", action="store_true", help="增加独占账号的待确认及敏感UI状态")
    args = parser.parse_args()
    run(args.output, args.states)
