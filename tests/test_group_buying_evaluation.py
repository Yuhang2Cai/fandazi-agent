"""检查 Task9 评测结构、指标和千级规则的拒绝边界，不模拟在线准确率。"""

from pathlib import Path

import pytest

from intent.local_rules import LocalRuleClassifier
from intent.local_exact_template_loader import load_local_exact_template
from intent.models import INTENT_NAMES
from tests.evaluate_group_buying_intents import load_cases, metrics


def test_dataset_is_balanced_and_main_intent_is_not_invented_for_composites():
    """意图各十条，复杂度各二十四条，多目标不强行指定唯一主标签。"""
    cases = load_cases(Path("tests/data/group_buying_intent_evaluation.yaml"))
    assert len(cases) == 168
    assert sum(case["group"] == "complexity" and case["expected_composite"] for case in cases) == 24
    assert sum(case["group"] == "complexity" and not case["expected_composite"] for case in cases) == 24
    assert all(case["expected_intent"] is None for case in cases if case["expected_composite"])


def test_every_exact_phrase_is_not_a_prefix_rule():
    """每一条都测试追加第二目标与否定，不能把千级数量变成子串分类捷径。"""
    classifier = LocalRuleClassifier()
    template = load_local_exact_template(Path("config/local_exact_intents.yaml"), INTENT_NAMES)
    for phrase, intent in template.index.items():
        # 实际全量循环验证，冲突或配置失效不能伪装成全部未命中而通过。
        assert classifier.classify(phrase).intent == intent
        assert classifier.classify(phrase + "，再查询我的优惠券") is None
        assert classifier.classify("不要" + phrase) is None
        assert classifier.classify(phrase + " https://example.invalid") is None


def test_only_observed_results_contribute_to_layer_rates():
    """构造独立的小样本校验统计，层调用不把最终来源误当所有请求都调用重型。"""
    rows = []
    for source, correct, latency in (("local_rule", True, 1), ("decision_model", True, 10), ("router_fallback", False, 20)):
        rows.append({"source": source, "expected_intent": "greeting", "predicted_intent": "greeting" if correct else "chitchat",
                     "initial_local_hit": source == "local_rule", "group": "intent", "is_composite": False,
                     "expected_composite": False, "confidence": .9, "latency_ms": latency})
    result = metrics(rows)
    assert result["intent_accuracy"] == pytest.approx(2 / 3)
    assert result["heldout_accuracy"] == .5
    assert result["layer_call_count"] == {"local": 3, "decision": 2, "heavy": 1}
    assert result["p95_latency_ms"] == 20
