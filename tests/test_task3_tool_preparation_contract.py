"""Task3 准备与支付契约专项验证：确认期限不能混用券有效期，支付凭证不能复用创建授权。"""

from pathlib import Path

import yaml


def test_preparation_and_payment_metadata_are_typed_and_private():
    """检验实际解析后的字段约束，防止 Agent 持久化错误的确认期限或把购买凭证用于支付。"""
    root = Path(__file__).resolve().parents[1] / "config" / "contracts"
    tools = yaml.safe_load((root / "agent-tools-v1.yaml").read_text(encoding="utf-8"))
    for name in ("purchase_quote", "refund_preparation", "complaint_preparation"):
        fields = tools["definitions"][name]["properties"]
        assert fields["confirmationExpiresAt"]["format"] == "date-time"
        assert fields["confirmationRuleVersion"]["type"] == "string"
    order = tools["definitions"]["order"]["properties"]
    assert order["paymentConfirmationGrantId"]["minLength"] == 1
    assert order["paymentConfirmationExpiresAt"]["format"] == "date-time"
    assert order["ruleVersion"]["const"] == "pay-v1"
    protocol = yaml.safe_load((root / "agent-protocol-v1.yaml").read_text(encoding="utf-8"))
    assert {"cityCode", "storeId", "dealId", "orderId"} <= set(protocol["inputRequiredPayload"]["properties"]["inputKey"]["enum"])
