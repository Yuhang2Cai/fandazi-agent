"""秒杀最小消费者契约：真实校验器接收可信业务原因，不扩展意图或模型工具集合。"""

import pytest
from service.contracts import Contracts


@pytest.mark.parametrize("version", ["1.1", "2.0", "2.1"])
def test_business_rejection_keeps_existing_category_and_stable_reason(version):
    """未开抢是明确业务拒绝；不得因不认识原因码而误判成网络故障或未知写入。"""
    contracts = Contracts()
    document = {"1.1": contracts.tools, "2.0": contracts.tools_v2, "2.1": contracts.tools_v21}[version]
    result = {"schemaVersion": version, "ok": False, "data": {}, "error": {
        "code": "CONFLICT", "reasonCode": "NOT_STARTED", "message": "活动尚未开始", "retryable": False}}
    contracts.validate(document, {"$ref": "#/commonResult"}, result)


def test_quote_accepts_authoritative_seckill_snapshot_without_new_tool():
    """既有报价工具携带服务器时间、活动版本和额度；测试不创建订单或提前预占库存。"""
    contracts = Contracts()
    contracts.tool_output("create_purchase_quote", {
        "quoteId": "quote-test", "dealId": "deal-test", "quantity": 1,
        "subtotalCents": 7900, "discountCents": 3910, "totalCents": 3990,
        "expiresAt": "2026-10-29T00:00:00Z", "confirmationGrantId": "grant-test", "dealVersion": 1,
        "activityId": "activity-test", "activityVersion": 1,
        "serverTime": "2026-10-28T23:59:00Z", "remainingQuota": 2})
    assert len(contracts.by_name) == 17


@pytest.mark.parametrize("version", ["2.0", "2.1", "2.2", "2.3"])
def test_public_cards_can_display_closed_order_and_unpaid_voucher(version):
    """工具成功后还需通过公开卡片校验，防止聊天把超时关闭或待支付券显示失败。"""
    contracts = Contracts()
    document = contracts.protocols[version]
    contracts.validate(document, {"$ref": "#/orderCardData"}, {
        "orderId": "order-test", "dealId": "deal-test", "storeId": "store-test", "quantity": 1,
        "totalCents": 3990, "status": "CLOSED_TIMEOUT", "createdAt": "2026-10-29T00:00:00Z", "canReview": False})
    contracts.validate(document, {"$ref": "#/voucherCardData"}, {
        "voucherId": "voucher-test", "orderId": "order-test", "dealTitle": "合成券", "storeName": "合成门店",
        "status": "PENDING_PAYMENT", "canRefund": False, "expiresAt": "2026-11-01T00:00:00Z"})
