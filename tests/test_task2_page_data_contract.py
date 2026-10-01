"""Task2 页面字段契约测试：真实金额与图片沿工具和卡片传递，缺图不伪装成其他套餐照片。"""

from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1] / "config" / "contracts"


@pytest.mark.parametrize("document,definition,fields", [
    ("agent-tools-v1.yaml", "voucher", {"amountCents", "createdAt", "imageAlt"}),
    ("agent-tools-v1.yaml", "refund_result", {"orderId", "storeId", "dealId", "storeName", "dealTitle", "imageUrl", "imageAlt", "expiresAt"}),
    ("agent-tools-v1.yaml", "refund_preparation", {"storeId", "dealId", "storeName", "imageUrl", "imageAlt", "canRefund"}),
    ("agent-protocol-v1.yaml", "orderCardData", {"storeName", "dealTitle", "imageUrl", "imageAlt"}),
    ("agent-protocol-v1.yaml", "voucherCardData", {"dealId", "storeId", "amountCents", "createdAt", "imageUrl", "imageAlt"}),
])
def test_page_fields_survive_strict_tool_and_card_schemas(document, definition, fields):
    """严格出口必须认识页面字段，不能让后端补齐后被新 Agent 拒绝或静默丢弃。"""
    data = yaml.safe_load((ROOT / document).read_text(encoding="utf-8"))
    schema = data["definitions"][definition] if "definitions" in data else data[definition]
    assert fields <= set(schema["properties"])
    # 金额不允许浮点；待支付券没有支付快照时，空值有明确业务含义。
    if definition in {"voucher", "voucherCardData"}:
        assert schema["properties"]["amountCents"]["type"] == ["integer", "null"]
        assert schema["properties"]["createdAt"]["format"] == "date-time"
    if "imageUrl" in fields:
        assert schema["properties"]["imageUrl"]["type"] == ["string", "null"]
        assert schema["properties"]["imageUrl"]["format"] == "uri"


def test_image_alternative_text_has_explicit_missing_image_semantics():
    """替代文本只能来自服务端，允许缺图空值，不要求客户端补虚构菜名。"""
    data = yaml.safe_load((ROOT / "agent-tools-v1.yaml").read_text(encoding="utf-8"))
    for kind in ("store", "deal", "order", "voucher"):
        assert data["definitions"][kind]["properties"]["imageAlt"]["type"] == ["string", "null"]
