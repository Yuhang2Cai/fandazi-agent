"""Task2 页面字段契约测试：真实金额与图片沿工具和卡片传递，缺图不伪装成其他套餐照片。"""

from pathlib import Path

import pytest
import yaml
from jsonschema import Draft7Validator, FormatChecker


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
        # Task13图片字段允许受控版本路径，oneOf和历史内联声明都用实际值校验，不猜测声明形状。
        validator = Draft7Validator(schema["properties"]["imageUrl"], format_checker=FormatChecker())
        assert validator.is_valid(None)
        assert validator.is_valid("https://example.com/dish.jpg")
        assert not validator.is_valid("unreviewed/dish.jpg")
        assert not validator.is_valid(123)


def test_image_alternative_text_has_explicit_missing_image_semantics():
    """替代文本只能来自服务端，允许缺图空值，不要求客户端补虚构菜名。"""
    data = yaml.safe_load((ROOT / "agent-tools-v1.yaml").read_text(encoding="utf-8"))
    for kind in ("store", "deal", "order", "voucher"):
        assert data["definitions"][kind]["properties"]["imageAlt"]["type"] == ["string", "null"]


@pytest.mark.parametrize("document,definition", [
    ("agent-tools-v1.yaml", "voucher"),
    ("agent-tools-v1.yaml", "refund_result"),
    ("agent-tools-v1.yaml", "refund_preparation"),
    ("agent-protocol-v1.yaml", "orderCardData"),
    ("agent-protocol-v1.yaml", "voucherCardData"),
])
@pytest.mark.parametrize("image,allowed", [
    (None, True),
    ("https://example.com/dish.jpg", True),
    ("/catalog-images/v1/full/tomato-egg-noodles-aaec774a72d9.jpg", True),
    ("/catalog-images/v1/thumb/tomato-egg-noodles-aaec774a72d9.jpg", True),
    ("dish.jpg", False),
    ("/other/dish.jpg", False),
    ("/catalog-images/v1/full/../dish-aaec774a72d9.jpg", False),
    ("/catalog-images/v1/full/dish-no-digest.jpg", False),
    (123, False),
])
def test_page_image_values_keep_reviewed_paths_and_legacy_compatibility(document, definition, image, allowed):
    """同一真实照片要经过工具/退款结果/订单及券卡片；受控路径可用，任意路径仍拒绝。

    校验完整字段语义而非从当前schema推导期望，防止退款出口遗漏新的版本化照片格式。
    """
    data = yaml.safe_load((ROOT / document).read_text(encoding="utf-8"))
    schema = data["definitions"][definition] if "definitions" in data else data[definition]
    # 同时开启URI格式检查，避免标准验证器默认不检查format而把任意字符串当成绝对URL。
    validator = Draft7Validator(schema["properties"]["imageUrl"], format_checker=FormatChecker())
    assert validator.is_valid(image) is allowed


@pytest.mark.parametrize("document,definition", [
    ("agent-tools-v1.yaml", "store"),
    ("agent-tools-v1.yaml", "deal"),
    ("agent-tools-v1.yaml", "voucher"),
    ("agent-tools-v1.yaml", "refund_result"),
    ("agent-tools-v1.yaml", "refund_preparation"),
    ("agent-protocol-v1.yaml", "storeCardData"),
    ("agent-protocol-v1.yaml", "dealCardData"),
    ("agent-protocol-v1.yaml", "orderCardData"),
    ("agent-protocol-v1.yaml", "voucherCardData"),
])
@pytest.mark.parametrize("image,allowed", [
    (None, True),
    ("https://example.com/dish.jpg", True),
    ("/catalog-images/v1/full/tomato-egg-noodles-aaec774a72d9.jpg", True),
    ("/catalog-images/v1/thumb/tomato-egg-noodles-aaec774a72d9.jpg", True),
    ("dish.jpg", False),
    ("/other/dish.jpg", False),
    ("/catalog-images/v1/full/../dish-aaec774a72d9.jpg", False),
    ("/catalog-images/v1/full/dish-no-digest.jpg", False),
    (123, False),
])
def test_reviewed_image_branches_remain_disjoint_without_optional_uri_checker(
        document, definition, image, allowed):
    """复现实际Agent镜像缺少URI可选检查器：受控路径仍唯一命中，任意相对路径仍拒绝。

    jsonschema对不可用的format检查保持成功；不能仅靠format让完整URI与根路径oneOf互斥。
    使用实例级检查器移除URI插件，不修改进程全局配置，也不假装容器已安装额外依赖。
    """
    data = yaml.safe_load((ROOT / document).read_text(encoding="utf-8"))
    schema = data["definitions"][definition] if "definitions" in data else data[definition]
    checker = FormatChecker()
    checker.checkers.pop("uri", None)
    validator = Draft7Validator(schema["properties"]["imageUrl"], format_checker=checker)
    assert validator.is_valid(image) is allowed
