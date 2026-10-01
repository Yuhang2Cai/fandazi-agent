"""Task2 真实接口数据验证：随机隔离账号、真实报价/支付/退款，不用客户端静态资源补齐页面。"""

import os
import uuid
from datetime import datetime, timezone

import httpx
import pytest
from pydantic import TypeAdapter


pytestmark = pytest.mark.skipif(os.getenv("RUN_TASK2_LIVE") != "1", reason="需要 Task2 最新 Spring 与真实 MySQL")


@pytest.fixture
def client():
    """每次独立注册测试账号；登录密码只存在本轮内存，不打印完整响应或授权。"""
    with httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=30) as http:
        registered = http.post("/api/auth/register", json={"username": "task2_" + uuid.uuid4().hex[:16], "password": uuid.uuid4().hex})
        assert registered.status_code == 201
        http.headers["Authorization"] = "Bearer " + registered.json()["token"]
        yield http


def assert_utc(value):
    """时间必须携带 UTC 偏移，不能把上海本地时间直接截断或追加错误时区。"""
    # Java 合法纳秒时间也能解析；不让 Python 3.10 的精度限制掩盖真正的时区断言。
    parsed = TypeAdapter(datetime).validate_python(value)
    assert parsed.tzinfo is not None and parsed.utcoffset() == timezone.utc.utcoffset(parsed)


def new_order(client, quantity=2):
    """只使用实际可售套餐报价，测试数量进入后端，不从设计稿取得金额。"""
    stores = client.get("/api/stores").json()
    for store in stores:
        deals = client.get(f"/api/stores/{store['publicId']}/deals").json()
        available = next((deal for deal in deals if deal["inventory"] >= quantity and deal["purchaseLimit"] >= quantity), None)
        if available is not None:
            break
    else:
        pytest.fail("真实目录没有足够库存的测试套餐")
    session = str(uuid.uuid4())
    quote = client.post("/api/purchases/quotes", json={"sessionId": session, "dealId": available["publicId"], "quantity": quantity})
    assert quote.status_code == 200
    prepared = quote.json()
    created = client.post("/api/group-orders", json={"sessionId": session, "dealId": prepared["dealId"], "quantity": quantity,
                           "confirmationGrant": prepared["confirmationGrant"], "idempotencyKey": str(uuid.uuid4())})
    assert created.status_code == 200
    return created.json(), prepared


def test_real_catalog_uses_uuid_and_has_actual_and_missing_image_paths(client):
    """每个目录公开 ID 都是 UUID；真实餐图和明确缺图各有路径，不能全用固定假图。"""
    stores = client.get("/api/stores").json()
    assert stores
    deals = []
    for store in stores:
        assert str(uuid.UUID(store["publicId"])) == store["publicId"]
        deals.extend(client.get(f"/api/stores/{store['publicId']}/deals").json())
    assert deals
    for deal in deals:
        assert str(uuid.UUID(deal["publicId"])) == deal["publicId"]
        assert {"imageUrl", "imageAlt"} <= deal.keys()
        assert type(deal["priceCents"]) is int
    picture = next((row["imageUrl"] for row in deals if row["imageUrl"]), None)
    assert picture is not None and any(row["imageUrl"] is None for row in deals)
    # 真正取得图片字节，而非只检查 URL 文本存在；不把页面截图当成套餐图片。
    with httpx.Client(trust_env=False, timeout=20, follow_redirects=True) as pictures:
        response = pictures.get(picture)
        assert response.status_code == 200
        assert response.headers.get("content-type", "").startswith("image/")
        assert len(response.content) > 100


def test_real_payment_snapshot_and_refund_summary_are_backend_owned(client):
    """未支付券无已付金额，付款后分摊相加严格等于实付，申请保持待处理且摘要完整。"""
    order, quote = new_order(client)
    assert_utc(order["createdAt"])
    assert order["quantity"] == 2 and order["totalCents"] == quote["totalCents"]
    assert order["storeName"] and order["dealTitle"]
    for voucher in order["vouchers"]:
        assert voucher["amountCents"] is None and voucher["canRefund"] is False
    paid = client.post(f"/api/group-orders/{order['orderId']}/mock-pay", json={"idempotencyKey": str(uuid.uuid4())})
    assert paid.status_code == 200
    result = paid.json()
    assert sum(row["amountCents"] for row in result["vouchers"]) == result["totalCents"]
    voucher = result["vouchers"][0]
    assert voucher["canRefund"] is True
    assert_utc(voucher["createdAt"])
    session = str(uuid.uuid4())
    prepared = client.post("/api/refunds/prepare", json={"sessionId": session, "voucherId": voucher["publicId"]})
    assert prepared.status_code == 200
    preview = prepared.json()
    assert preview["amountCents"] == voucher["amountCents"]
    assert preview["storeName"] == result["storeName"] and preview["dealTitle"] == result["dealTitle"]
    assert_utc(preview["expiresAt"])
    submitted = client.post("/api/refunds", json={"sessionId": session, "voucherId": voucher["publicId"],
                              "reason": "隔离验证行程调整", "confirmationGrant": preview["confirmationGrant"]})
    assert submitted.status_code == 200
    summary = submitted.json()
    assert summary["status"] == "REQUESTED" and summary["amountCents"] == voucher["amountCents"]
    assert summary["orderId"] == result["orderId"] and summary["storeName"] == result["storeName"]
    assert {"imageUrl", "imageAlt", "dealId", "storeId", "expiresAt"} <= summary.keys()
    assert_utc(summary["createdAt"])
    fetched = client.get(f"/api/refunds/{summary['requestId']}")
    assert fetched.status_code == 200 and fetched.json() == summary
    # 提交后资格从同一后端刷新，不能继续以 UNUSED 推导可退款。
    checked = client.get(f"/api/vouchers/{voucher['publicId']}")
    assert checked.status_code == 200 and checked.json()["canRefund"] is False
