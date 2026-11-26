"""验证 Task2 开发夹具的真实 API 状态和归属；仅显式在线运行，不生成业务数据。"""

import json
import os
import uuid
from pathlib import Path

import httpx
import pytest


# 场景名称属于测试约定，账号、资源编号、金额和资格必须读取后端运行清单与接口。
SCENARIOS = (
    "no_orders", "pending_payment", "refundable", "refund_requested",
    "reviewable", "reviewed", "no_candidates",
)
pytestmark = pytest.mark.skipif(
    os.getenv("RUN_TASK2_LIVE") != "1", reason="需要真实 MySQL 与显式开启的 development 夹具",
)


@pytest.fixture(scope="module")
def fixtures():
    """读取本机忽略目录中的随机凭据；不在断言或日志中输出密码与登录响应。"""
    root = Path(os.environ.get("MOBILE_PROJECT_ROOT", "C:/fdz-build"))
    manifest = json.loads((root / ".runtime/task2-fixtures.json").read_text(encoding="utf-8-sig"))
    entries = manifest["scenarios"]
    # 防止把重复账号的状态覆盖误当作七种独立数据，保留每个 owner 的实际清单。
    assert {entry["scenario"] for entry in entries} == set(SCENARIOS)
    assert len({entry["username"] for entry in entries}) == len(SCENARIOS)
    return {entry["scenario"]: entry for entry in entries}


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_real_isolated_fixture_states_and_ownership(fixtures, scenario):
    """本人状态可读、他人订单不可读；可评价事实只用于夹具，不调用延期核销流程。"""
    entry = fixtures[scenario]
    with httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=30) as client:
        login = client.post("/api/auth/login", json={"username": entry["username"], "password": entry["password"]})
        assert login.status_code == 200
        client.headers["Authorization"] = "Bearer " + login.json()["token"]
        listed = client.get("/api/group-orders")
        assert listed.status_code == 200
        orders = listed.json()

        # 空账号不靠端上隐藏数据模拟；其余账号均由独立真实订单构成对应场景。
        if scenario == "no_orders":
            assert orders == []
        else:
            assert len(orders) == 1 and orders[0]["orderId"] == entry["orderId"]
            order = orders[0]
            detail = client.get(f"/api/group-orders/{entry['orderId']}")
            assert detail.status_code == 200 and detail.json() == order
            vouchers = order["vouchers"]
            assert {voucher["publicId"] for voucher in vouchers} == set(entry["voucherIds"])

            if scenario == "pending_payment":
                assert order["status"] == "PENDING_PAYMENT"
                assert all(voucher["amountCents"] is None and not voucher["canRefund"] for voucher in vouchers)
            else:
                # 已付快照按券分摊不得丢失余分，不能按当前套餐价格重新计算退款额。
                assert sum(voucher["amountCents"] for voucher in vouchers) == order["totalCents"]
            if scenario == "refundable":
                assert all(voucher["canRefund"] for voucher in vouchers)
            if scenario == "refund_requested":
                progress = client.get(f"/api/refunds/{entry['requestId']}")
                assert progress.status_code == 200
                assert progress.json()["status"] == "REQUESTED"
                assert progress.json()["orderId"] == order["orderId"]
                assert not any(voucher["canRefund"] for voucher in vouchers)
            if scenario == "reviewable":
                assert order["canReview"] is True
                assert any(voucher["status"] == "REDEEMED" for voucher in vouchers)
            if scenario == "reviewed":
                assert order["canReview"] is False
            if scenario == "no_candidates":
                assert not any(voucher["canRefund"] for voucher in vouchers)
                assert order["imageUrl"] is None

            # 不仅检查页面资格布尔值，还从真实准备入口复验不可退的状态，防止读写规则漂移。
            denied_reasons = {
                "pending_payment": "未支付订单不可退款",
                "refund_requested": "该团购券已申请退款",
                "reviewable": "已核销团购券不可退款",
                "reviewed": "已核销团购券不可退款",
                "no_candidates": "团购券当前不可退款",
            }
            if scenario in denied_reasons:
                denied = client.post("/api/refunds/prepare", json={
                    "sessionId": str(uuid.uuid4()), "voucherId": vouchers[0]["publicId"],
                })
                assert denied.status_code == 400
                assert denied.json() == {"code": "DOMAIN_ERROR", "error": denied_reasons[scenario]}

        # 使用其他夹具的真实编号做负面验证，不能仅证明“随机不存在编号”被拒绝。
        other = next(value for key, value in fixtures.items() if key != scenario and value["orderId"])
        forbidden = client.get(f"/api/group-orders/{other['orderId']}")
        # 普通业务 API 现有契约统一返回 400 DOMAIN_ERROR；同时断言准确信息与封闭载荷，
        # 防止把随机校验失败、服务器异常或携带他人摘要的拒绝响应误算成归属隔离通过。
        assert forbidden.status_code == 400
        assert forbidden.json() == {"code": "DOMAIN_ERROR", "error": "团购订单不存在"}
