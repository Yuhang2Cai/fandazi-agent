import pytest

from intent.models import ModelDecision
from intent.policy import DecisionPolicy


def test_policy_accepts_confident_separated_result():
    """置信度达标且最高分与次高分分离时，直接接受模型结果。"""
    policy = DecisionPolicy(confidence_threshold=0.70, margin_threshold=0.10)
    result = ModelDecision("order", 0.82, {"order": 0.82, "refund_after_sale": 0.12})

    assert policy.evaluate(result) == (True, None)


def test_policy_rejects_low_confidence():
    """置信度低于阈值时，必须触发下一层兜底。"""
    policy = DecisionPolicy(0.70, 0.10)
    result = ModelDecision("order", 0.69, {"order": 0.69, "refund_after_sale": 0.20})

    assert policy.evaluate(result) == (False, "low_confidence")


def test_policy_rejects_close_candidates():
    """两个候选分数过近时，即使最高分较高也不能直接接受。"""
    policy = DecisionPolicy(0.70, 0.10)
    result = ModelDecision("order", 0.76, {"order": 0.76, "refund_after_sale": 0.70})

    assert policy.evaluate(result) == (False, "ambiguous_scores")


def test_policy_rejects_invalid_confidence():
    """置信度超出概率范围时，模型结果应被视为非法。"""
    policy = DecisionPolicy(0.70, 0.10)
    result = ModelDecision("order", 1.10, {"order": 1.10, "refund_after_sale": 0.0})

    with pytest.raises(ValueError, match="confidence"):
        policy.evaluate(result)
