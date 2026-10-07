"""真实新进程冒烟：必须显式启用，内部令牌来自环境，不打印或保存密钥与完整敏感事件。"""

import os
import time
import uuid

import httpx
import jwt
import pytest


pytestmark = pytest.mark.skipif(os.getenv("RUN_AGENT_LIVE") != "1", reason="需显式启用真实新 Agent 进程")


def test_live_health_jwt_and_greeting_ndjson():
    """核对实际服务来源与严格鉴权，再通过真实三层入口运行问候并检查协议序号。"""
    import json
    from service.contracts import Contracts
    secret = os.environ["AGENT_INTERNAL_TOKEN"]
    root = os.getenv("NEW_AGENT_URL", "http://127.0.0.1:8091")
    with httpx.Client(base_url=root, trust_env=False, timeout=90) as client:
        health = client.get("/internal/v1/health")
        assert health.status_code == 200
        assert health.json()["entryPoint"] == "service.app:create_app"
        assert health.json()["sourceRoot"].replace("\\", "/").endswith("-Demo-master")
        assert client.post("/internal/v1/agent/runs", json={}).status_code == 401
        body = dict(schemaVersion="1.1", userId="live-smoke-only", sessionId="live-smoke-session",
                    traceId=str(uuid.uuid4()), runId=str(uuid.uuid4()), query="你好", context={})
        wrong = jwt.encode({"sub": "different-user", "exp": int(time.time()) + 60}, secret, algorithm="HS256")
        assert client.post("/internal/v1/agent/runs", json=body, headers={"Authorization": "Bearer " + wrong}).status_code == 403
        token = jwt.encode({"sub": body["userId"], "exp": int(time.time()) + 60}, secret, algorithm="HS256")
        response = client.post("/internal/v1/agent/runs", json=body, headers={"Authorization": "Bearer " + token})
        assert response.status_code == 200
        events = [json.loads(line) for line in response.text.splitlines()]
        for event in events:
            Contracts().event(event)
        assert [item["sequence"] for item in events] == list(range(len(events)))
        assert events[-1]["status"] == "succeeded"
        assert events[-1]["eventType"] == "run_completed"
        assert "饭搭子" in events[-1]["payload"]["message"]
