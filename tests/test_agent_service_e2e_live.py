"""双服务真实闭环：注册隔离账号，走 Spring 公开网关与新 Agent，不直接伪造内部授权。"""

import os
import uuid

import httpx
import pytest


pytestmark = pytest.mark.skipif(os.getenv("RUN_AGENT_LIVE") != "1", reason="需真实 Spring/MySQL/新 Agent 同时运行")


@pytest.fixture
def backend():
    """每个场景使用真实注册的隔离账号，密码动态生成且不写入结果或源码。"""
    # 新进程重启必须确认可用后才注册场景，不能把启动竞争误报成模型或业务失败。
    with httpx.Client(base_url="http://127.0.0.1:8091", trust_env=False, timeout=5) as probe:
        assert probe.get("/internal/v2/health").status_code == 200
    with httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=120) as client:
        name = "task3_" + uuid.uuid4().hex[:16]
        response = client.post("/api/auth/register", json=dict(username=name, password=uuid.uuid4().hex))
        assert response.status_code == 201
        client.headers["Authorization"] = "Bearer " + response.json()["token"]
        yield client


def message(client, session, query):
    """公开接口只带用户文字与确认模式；身份、runId、traceId 和凭证由 Spring/Agent 维护。"""
    response = client.post(f"/api/agent/sessions/{session}/messages", json={"text": query, "mode": "CONFIRM"})
    assert response.status_code == 200
    result = response.json()
    assert result["status"] != "FAILED", {"status": result["status"], "error": result.get("error")}
    # 私有授权值不能进入返回卡片、输入候选或审计事件。
    for forbidden in ("confirmationGrantId", "paymentConfirmationGrantId", "confirmationGrant"):
        assert forbidden not in response.text
    return result


def test_spring_gateway_uses_new_agent_for_greeting_and_empty_orders(backend):
    """网关代理新入口，空订单只给空结果，不能显示静态推荐或触发购买。"""
    greeting = message(backend, str(uuid.uuid4()), "你好")
    assert greeting["status"] == "COMPLETED"
    assert "饭搭子" in greeting["message"]
    orders = message(backend, str(uuid.uuid4()), "查询我的团购订单")
    assert orders["status"] == "COMPLETED"
    assert not orders["cards"]
    assert "没有" in orders["message"]


def test_spring_complaint_pause_and_explicit_confirmation(backend):
    """真实 MySQL 保存追问与准备，最终只有明确确认后才创建投诉工单。"""
    session = str(uuid.uuid4())
    result = message(backend, session, "我要投诉平台客服")
    for _ in range(3):
        if result["status"] != "NEEDS_INPUT":
            break
        key = result["candidateCart"].get("inputKey")
        assert key in {"subject", "description"}
        result = message(backend, session, "客服服务" if key == "subject" else "这是隔离验收反馈，请检查客服服务流程。")
    assert result["status"] == "AWAITING_CONFIRMATION"
    assert result["candidateCart"]["action"] == "submit_complaint"
    completed = message(backend, session, "确认投诉")
    assert completed["status"] == "COMPLETED"
    assert "投诉已提交" in completed["message"]


def test_spring_refund_uses_owned_voucher_and_waits_for_confirmation(backend):
    """由真实目录报价和模拟支付准备本人券，Agent 选券补原因后只提交申请、不冒充到账。"""
    stores = backend.get("/api/stores").json()
    assert stores
    deals = backend.get(f"/api/stores/{stores[0]['publicId']}/deals").json()
    assert deals
    setup = str(uuid.uuid4())
    quote = backend.post("/api/purchases/quotes", json=dict(dealId=deals[0]["publicId"], quantity=1, sessionId=setup))
    assert quote.status_code == 200
    prepared = quote.json()
    order = backend.post("/api/group-orders", json=dict(quoteId=prepared["quoteId"], dealId=prepared["dealId"], quantity=1, sessionId=setup,
                         confirmationGrant=prepared["confirmationGrant"], idempotencyKey=str(uuid.uuid4())))
    assert order.status_code == 200
    paid = backend.post(f"/api/group-orders/{order.json()['orderId']}/mock-pay", json=dict(idempotencyKey=str(uuid.uuid4())))
    assert paid.status_code == 200
    session = str(uuid.uuid4())
    candidates = message(backend, session, "申请团购券退款")
    assert candidates["status"] == "NEEDS_INPUT"
    assert candidates["candidateCart"]["inputKey"] == "voucherId"
    voucher = paid.json()["vouchers"][0]["publicId"]
    reason = message(backend, session, "选择团购券 " + voucher)
    assert reason["candidateCart"]["inputKey"] == "reason"
    summary = message(backend, session, "行程调整，隔离验收退款场景")
    assert summary["status"] == "AWAITING_CONFIRMATION"
    assert summary["candidateCart"]["amountCents"] == paid.json()["totalCents"]
    completed = message(backend, session, "确认退款")
    assert completed["status"] == "COMPLETED"
    assert "等待处理" in completed["message"]
    assert "到账" not in completed["message"]


def test_spring_composite_read_request_uses_real_planner_and_dag(backend):
    """复合只读请求必须真实进入重型 Planner 与两个工具，不能用固定回答伪装执行图。"""
    result = message(backend, str(uuid.uuid4()), "查询我的团购订单，另外告诉我团购券退款规则。")
    assert result["status"] == "COMPLETED"
    decided = next(item for item in result["events"] if item["type"] == "intent_decided")
    assert decided["payload"]["intent"] == "composite" and "isComposite" not in decided["payload"]
    tools = {item["toolName"] for item in result["events"] if item["type"] == "tool_result"}
    assert {"list_user_orders", "query_faq"} <= tools
