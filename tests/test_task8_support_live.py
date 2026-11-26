"""Task8 后端真实准备检查：目录、筛选与一次可恢复错误均由实际 HTTP 服务提供，不制造客户端业务事实。"""

import json
import os
import uuid
from pathlib import Path

import httpx
import pytest


pytestmark = pytest.mark.skipif(os.getenv("RUN_TASK8_LIVE") != "1", reason="需要真实开发 Spring/MySQL 及显式错误验证开关")


def test_support_catalog_and_owned_one_shot_error():
    """独立注册账号后读取目录；一次 503 后重试读取同一真实列表，其他账号完全不受影响。"""
    with httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=15) as client:
        # 凭据动态生成仅驻留内存，报告不记录账号、密码或 JWT。
        registered = client.post("/api/auth/register", json={"username": "task8_" + uuid.uuid4().hex[:16], "password": uuid.uuid4().hex})
        assert registered.status_code == 201
        client.headers["Authorization"] = "Bearer " + registered.json()["token"]
        categories = client.get("/api/faqs/categories")
        assert categories.status_code == 200
        catalog = categories.json()
        assert {"purchase-flow", "refund-eligibility", "account-login"} <= {row["id"] for row in catalog}
        items = client.get("/api/faqs", params={"category": "purchase-flow"}).json()
        assert len(items) == 1 and items[0]["id"] == "purchase-flow"
        assert client.get("/api/faqs", params={"category": "purchase-flow", "keyword": "账号"}).json() == []
        types = client.get("/api/complaints/types")
        assert types.status_code == 200
        assert {row["label"] for row in types.json()} == {"商品问题", "支付问题", "商家服务", "订单问题", "账号问题", "其他问题"}
        before = client.get("/api/group-orders")
        assert before.status_code == 200 and before.json() == []
        assert client.post("/api/development/order-failure").status_code == 200
        # 另一个真实注册账号读取正常列表，不能消耗或受到本人启动的一次故障影响。
        other = client.post("/api/auth/register", json={"username": "task8_" + uuid.uuid4().hex[:16], "password": uuid.uuid4().hex})
        assert other.status_code == 201
        other_orders = client.get("/api/group-orders", headers={"Authorization": "Bearer " + other.json()["token"]})
        assert other_orders.status_code == 200 and other_orders.json() == []
        # 未认证用户不能操控故障；不把错误注入变成绕过资源归属的管理 API。
        assert client.post("/api/development/order-failure", headers={"Authorization": ""}).status_code == 401
        assert client.get("/api/group-orders", headers={"Authorization": ""}).status_code == 401
        # 放行框架内部 ERROR 分发不等于放行用户直接访问的 /error 或普通业务接口。
        assert client.get("/error", headers={"Authorization": ""}).status_code == 401
        first = client.get("/api/group-orders")
        assert first.status_code == 503
        second = client.get("/api/group-orders")
        assert second.status_code == 200 and second.json() == before.json()


def test_owned_refund_progress_reloads_from_voucher():
    """只读既有开发申请，验证重进进度与首次回执一致；他人、无申请、未认证均不能读取伪造进度。"""
    # 恢复与独立验收各自指定新隔离清单，只读其凭据和资源，不能重置旧验收业务事实。
    manifest = json.loads((Path(os.environ.get("MOBILE_PROJECT_ROOT", "C:/fdz-build")) /
                           os.environ.get("TASK8_FIXTURE_MANIFEST", ".runtime/task2-fixtures.json"))
                          .read_text(encoding="utf-8-sig"))
    entries = {entry["scenario"]: entry for entry in manifest["scenarios"]}
    with httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=15) as client:
        def headers_for(scenario):
            """动态清单仅用于登录，不输出密码/JWT，也不重置已被 Android 消费的场景。"""
            entry = entries[scenario]
            response = client.post("/api/auth/login", json={"username": entry["username"], "password": entry["password"]})
            assert response.status_code == 200
            return {"Authorization": "Bearer " + response.json()["token"]}

        applicant = entries["refund_requested"]
        owner_headers = headers_for("refund_requested")
        first_receipt = client.get(f"/api/refunds/{applicant['requestId']}", headers=owner_headers)
        assert first_receipt.status_code == 200
        reopened = client.get(f"/api/refunds/by-voucher/{applicant['voucherIds'][0]}", headers=owner_headers)
        assert reopened.status_code == 200 and reopened.json() == first_receipt.json()
        assert reopened.json()["status"] == "REQUESTED"
        # 未拥有的券统一拒绝，不泄漏订单、金额、原因或是否已有申请。
        stranger = client.get(f"/api/refunds/by-voucher/{applicant['voucherIds'][0]}", headers=headers_for("no_orders"))
        assert stranger.status_code == 400 and stranger.json() == {"code": "DOMAIN_ERROR", "error": "团购券不存在"}
        no_request = entries["no_candidates"]
        absent = client.get(f"/api/refunds/by-voucher/{no_request['voucherIds'][0]}", headers=headers_for("no_candidates"))
        assert absent.status_code == 404
        assert client.get(f"/api/refunds/by-voucher/{applicant['voucherIds'][0]}").status_code == 401


@pytest.mark.skipif(os.getenv("RUN_AGENT_LIVE") != "1", reason="需要真实新 Agent 模型、规划与持久化")
def test_live_composite_city_question_resumes_and_keeps_actual_faq():
    """无城市的复合请求先追问，城市取真实目录；空门店支路也不能吞掉独立成功的退款规则。"""
    with httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=120) as client:
        # 城市仅用后端目录现有值，不在产品、测试或 Android 写死默认位置。
        catalog = client.get("/api/stores")
        assert catalog.status_code == 200 and catalog.json()
        city = catalog.json()[0]["cityCode"]
        registered = client.post("/api/auth/register", json={"username": "city8_" + uuid.uuid4().hex[:16], "password": uuid.uuid4().hex})
        assert registered.status_code == 201
        client.headers["Authorization"] = "Bearer " + registered.json()["token"]
        expected = client.get("/api/faqs", params={"keyword": "退款"})
        assert expected.status_code == 200 and expected.json()
        session = str(uuid.uuid4())
        path = f"/api/agent/sessions/{session}/messages"
        first = client.post(path, json={"text": "查退款规则并推荐火锅套餐", "mode": "CONFIRM"})
        assert first.status_code == 200
        paused = first.json()
        assert paused["status"] == "NEEDS_INPUT" and paused["candidateCart"]["inputKey"] == "cityCode"
        assert not any(item["type"] == "tool_result" for item in paused["events"])
        resumed = client.post(path, json={"text": city, "mode": "CONFIRM"})
        assert resumed.status_code == 200
        result = resumed.json()
        # 允许目录没有火锅导致依赖支路失败，不把不存在的套餐作为通过条件；独立 FAQ 必须实际成功并公开。
        assert result["status"] in {"COMPLETED", "FAILED"}
        tools = {item["toolName"] for item in result["events"] if item["type"] == "tool_result"}
        assert {"search_stores", "query_faq"} <= tools
        visible = result["message"] + "\n" + "\n".join(item["payload"].get("delta", "") for item in result["events"] if item["type"] == "text_delta")
        assert any(item["answer"] in visible for item in expected.json())
        if result["status"] == "FAILED":
            assert result["events"][-1]["type"] == "failed"
        assert not any(name in tools for name in ("request_refund", "submit_complaint", "create_group_buy_order", "pay_mock_order"))
