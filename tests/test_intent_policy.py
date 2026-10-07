"""验证当前团购意图契约的离线回归，依赖真实模块与受控外部替身。

本次将现行测试输入迁移到团购标签；历史实验脚本和结果保持原版本，不能横向混比。
"""

import pytest

from intent.models import ModelDecision
from intent.policy import DecisionPolicy


def test_policy_accepts_confident_separated_result():
    """置信度达标且最高分与次高分分离时，直接接受模型结果。"""
    policy = DecisionPolicy(confidence_threshold=0.80, margin_threshold=0.10)
    result = ModelDecision("group_buy_order", 0.82, {"group_buy_order": 0.82, "refund_after_sale": 0.12})

    assert policy.evaluate(result) == (True, None)


def test_policy_rejects_low_confidence():
    """置信度低于阈值时，必须触发下一层兜底。"""
    policy = DecisionPolicy(0.80, 0.10)
    result = ModelDecision("group_buy_order", 0.79, {"group_buy_order": 0.79, "refund_after_sale": 0.20})

    assert policy.evaluate(result) == (False, "low_confidence")


def test_policy_rejects_low_complexity_confidence():
    """复杂度置信度不足时，不能冒险把请求送入错误的单意图或 DAG 流程。"""
    policy = DecisionPolicy(0.80, 0.10)
    result = ModelDecision(
        "store_recommendation",
        0.92,
        {"store_recommendation": 0.92, "review_query": 0.10},
        is_composite=True,
        complexity_confidence=0.65,
    )

    assert policy.evaluate(result) == (False, "low_complexity_confidence")


def test_policy_rejects_close_candidates():
    """两个候选分数过近时，即使最高分较高也不能直接接受。"""
    policy = DecisionPolicy(0.80, 0.10)
    # 置信度已达标，但分差仅 0.06；避免测试先落入低置信度分支而失去分差覆盖。
    result = ModelDecision("group_buy_order", 0.86, {"group_buy_order": 0.86, "refund_after_sale": 0.80})

    assert policy.evaluate(result) == (False, "ambiguous_scores")


def test_policy_rejects_invalid_confidence():
    """置信度超出概率范围时，模型结果应被视为非法。"""
    policy = DecisionPolicy(0.80, 0.10)
    result = ModelDecision("group_buy_order", 1.10, {"group_buy_order": 1.10, "refund_after_sale": 0.0})

    with pytest.raises(ValueError, match="confidence"):
        policy.evaluate(result)
