"""新服务接口回归：真实运行状态机和 NDJSON，外部模型与 Spring 使用隔离测试边界。"""

import copy
import time
import uuid

import jwt
from fastapi.testclient import TestClient

from intent.models import ModelDecision


class MemoryStore:
    """仅用于测试的状态仓库，模拟进程重建时可读取已保存的任务，生产不使用它。"""

    def __init__(self):
        """初始化隔离字典，不连接或覆盖实际用户数据库。"""
        self.rows = {}

    def load(self, run_id):
        """复制状态，防止测试通过共享可变对象绕过真正的持久化调用。"""
        return copy.deepcopy(self.rows.get(run_id))

    def save(self, state):
        """保存独立快照，供新建引擎恢复同一任务。"""
        self.rows[state["runId"]] = copy.deepcopy(state)


class Classifier:
    """可控分类边界；测试工作流不得根据关键词自行重新分类。"""

    def __init__(self, intent="refund_after_sale"):
        """设置本组固定目标，并记录实际分类次数。"""
        self.intent = intent
        self.calls = []

    def decide(self, query, trace_id):
        """提供三层编排器同样的输出属性；退款自由文本恢复需再次辨别问候。"""
        self.calls.append(query)
        return ModelDecision(self.intent, 1.0, {self.intent: 1.0})


class Extractor:
    """模拟结构化槽位模型，初始退款没有假造券号或原因。"""

    async def extract(self, query, context):
        """返回空槽位，以真实触发选券和原因补充两个暂停。"""
        return {}


class Tools:
    """Spring 隔离边界只返回合成公开资源与准备凭证，记录写入调用以检查确认闸门。"""

    def __init__(self):
        """建立非真实测试数据；时间明确为 UTC，不保存生产凭据。"""
        self.calls = []
        self.vouchers = [dict(publicId=f"fixture-voucher-{i}", orderId="fixture-order",
                              dealId="fixture-deal", dealTitle="隔离测试套餐", storeId="fixture-store",
                              storeName="隔离测试门店", status="UNUSED", canRefund=True,
                              expiresAt="2030-01-01T00:00:00Z", redeemedAt=None) for i in (1, 2)]

    async def invoke(self, name, payload, request, task_id, action_version=1):
        """按真实工具包装层返回结果，写工具只记录申请状态，不冒充退款到账。"""
        self.calls.append((name, copy.deepcopy(payload), request.run_id, task_id))
        if name == "list_user_vouchers":
            return {"vouchers": self.vouchers}
        if name == "prepare_refund":
            return dict(voucherId=payload["voucherId"], orderId="fixture-order", dealTitle="隔离测试套餐",
                        amountCents=5650, expiresAt="2030-01-01T00:00:00Z",
                        confirmationGrantId="isolated-reference", confirmationExpiresAt="2030-01-01T00:00:00Z",
                        confirmationRuleVersion="refund-v1")
        if name == "request_refund":
            return dict(requestId="fixture-refund", voucherId=payload["voucherId"], status="REQUESTED",
                        reason=payload["reason"], createdAt="2026-10-01T00:00:00Z")
        raise AssertionError(f"测试不允许额外工具调用：{name}")


def build(intent="refund_after_sale", store=None, tools=None):
    """真实创建新应用与状态机，所有依赖仅在测试显式注入，不提供生产假数据降级。"""
    from service.app import create_app
    from service.engine import RunEngine

    secret = uuid.uuid4().hex + uuid.uuid4().hex
    store, tools, classifier = store or MemoryStore(), tools or Tools(), Classifier(intent)
    engine = RunEngine(classifier, Extractor(), tools, store)
    return TestClient(create_app(engine=engine, internal_secret=secret)), secret, store, tools, classifier


def send(client, secret, query, *, user="42", run="fixture-run", confirmed=False, token_user=None):
    """每轮新 traceId，同一任务沿用 runId；签名身份由测试调用方明确设置。"""
    token = jwt.encode({"sub": token_user or user, "exp": int(time.time()) + 60}, secret, algorithm="HS256")
    return client.post("/internal/v1/agent/runs", headers={"Authorization": f"Bearer {token}"},
                       json=dict(schemaVersion="1.1", userId=user, sessionId="fixture-session", runId=run,
                                 traceId=str(uuid.uuid4()), query=query,
                                 context={"mode": "confirm", "confirmationAccepted": confirmed}))


def events(response):
    """逐行解析真实 NDJSON，不能把 HTTP 200 单独作为业务通过证据。"""
    import json
    assert response.status_code == 200
    return [json.loads(line) for line in response.text.splitlines() if line]


def test_health_identifies_new_source_and_protocol():
    """健康响应必须指向本次交付源码根目录；隔离构建目录也必须准确，不能依赖检出目录名称。"""
    from pathlib import Path
    client, *_ = build()
    health = client.get("/internal/v1/health").json()
    assert health["schemaVersion"] == "1.1"
    assert health["service"] == "group-buying-agent"
    # 依据当前测试文件所在交付树计算预期；错误服务即使目录名称相同也不能通过。
    assert Path(health["sourceRoot"]).resolve() == Path(__file__).resolve().parents[1]
    assert health["entryPoint"] == "service.app:create_app"


def test_missing_jwt_and_wrong_subject_are_rejected():
    """内部 JWT 必须绑定请求用户，不能拿另一用户的短时令牌调用其任务。"""
    client, secret, *_ = build()
    assert client.post("/internal/v1/agent/runs", json={}).status_code == 401
    assert send(client, secret, "申请退款", token_user="43").status_code == 403


def test_greeting_uses_classifier_and_does_not_call_business_tools():
    """问候仍通过注入的三层入口，服务不得另建关键词分类捷径。"""
    client, secret, _, tools, classifier = build("greeting")
    result = events(send(client, secret, "你好"))
    assert classifier.calls == ["你好"]
    assert not tools.calls
    assert result[-1]["eventType"] == "run_completed"
    assert result[-1]["status"] == "succeeded"
    assert all(item["schemaVersion"] == "1.1" for item in result)
    assert [item["sequence"] for item in result] == list(range(len(result)))


def test_refund_selection_reason_and_confirmation_are_separate_rounds():
    """精确选券、填原因、确认四轮保持任务身份；准备不代表用户已授权提交。"""
    client, secret, _, tools, classifier = build()
    first = events(send(client, secret, "申请退款"))
    assert first[-1]["eventType"] == "input_required"
    assert first[-1]["payload"]["inputKey"] == "voucherId"
    assert len(first[-1]["payload"]["candidates"]) == 2
    second = events(send(client, secret, "选择团购券 fixture-voucher-2"))
    assert second[-1]["payload"]["inputKey"] == "reason"
    third = events(send(client, secret, "行程调整"))
    assert third[-1]["eventType"] == "confirmation_required"
    assert third[-1]["payload"]["summary"]["amountCents"] == 5650
    assert "isolated-reference" not in str(third)
    assert not any(call[0] == "request_refund" for call in tools.calls)
    fourth = events(send(client, secret, "确认退款", confirmed=True))
    assert fourth[-1]["status"] == "succeeded"
    assert sum(call[0] == "request_refund" for call in tools.calls) == 1
    assert classifier.calls == ["申请退款", "行程调整"]
    assert {event["runId"] for group in (first, second, third, fourth) for event in group} == {"fixture-run"}
    assert len({group[0]["traceId"] for group in (first, second, third, fourth)}) == 4


def test_cancelled_waiting_task_performs_no_business_write():
    """取消是合法终态，不得继续准备或提交退款。"""
    client, secret, _, tools, _ = build()
    events(send(client, secret, "申请退款"))
    result = events(send(client, secret, "取消"))
    assert result[-1]["status"] == "cancelled"
    assert not any(call[0] == "request_refund" for call in tools.calls)


def test_new_engine_restores_waiting_task_and_checks_ownership():
    """重建应用后从状态仓库恢复，跨用户不得读取旧任务候选或内部凭证。"""
    client, secret, store, tools, _ = build()
    events(send(client, secret, "申请退款"))
    restored, next_secret, _, _, classifier = build(store=store, tools=tools)
    assert send(restored, next_secret, "申请退款", user="43").status_code == 403
    result = events(send(restored, next_secret, "选择团购券 fixture-voucher-1"))
    assert result[-1]["payload"]["inputKey"] == "reason"
    assert not classifier.calls
