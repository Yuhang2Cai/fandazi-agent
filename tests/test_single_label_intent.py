"""十三类分类器的行为回归：验证单问题、候选边界和重型兜底。

测试替身仅替换外部模型响应，实际适配器、策略和编排器均使用生产实现。
错误分支必须触发兜底，不能把低置信度请求直接当作复合执行。
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from intent.decision_model_adapter import DecisionModelAdapter, InvalidModelOutput
from intent.models import ModelDecision
from intent.orchestrator import IntentDecisionOrchestrator
from intent.policy import DecisionPolicy
from intent.router_fallback_adapter import RouterFallbackAdapter
from intent.template_loader import load_intent_template


def template():
    """读取真实模板，确保十三类目录可以被所有模型消费者加载。"""
    return load_intent_template(Path(__file__).resolve().parents[1] / "config/intent_templates.yaml")


def test_composite_choice_needs_no_separate_complexity_answer():
    """缺少 noul 仍可返回 composite；重复加入复合问题会使本断言失败。"""
    calls = []

    def response(**kwargs):
        """冻结 SDK 的真实 choice 对象边界，不提供任何复杂度字段。"""
        calls.append(kwargs)
        return SimpleNamespace(choices={"intent": SimpleNamespace(
            choice="composite", confidence=0.94, probabilities={"composite": 0.94, "faq": 0.06})})

    result = DecisionModelAdapter(SimpleNamespace(system_one=response), template()).classify("查看订单，同时解释退款规则")
    assert result.intent == "composite"
    assert set(calls[0]["questions"]) == {"intent"}
    assert "is_composite" not in vars(result)
    assert "complexity_confidence" not in vars(result)


def test_fallback_accepts_thirteen_class_single_label_json():
    """重型输出没有布尔字段仍被接受，防止协议删除后全部进入范围外。"""
    payload = {"intent": "composite", "confidence": 0.9, "scores": {"composite": 0.9, "faq": 0.1}}
    model = SimpleNamespace(invoke=lambda _: SimpleNamespace(content=json.dumps(payload)))
    assert RouterFallbackAdapter(model, template()).classify("查订单及优惠券").intent == "composite"


@pytest.mark.parametrize("confidence,scores,reason", [
    (0.79, {"coupon": 0.9, "faq": 0.1}, "low_confidence"),
    (0.9, {"coupon": 0.55, "faq": 0.46}, "ambiguous_scores"),
    (0.9, {"coupon": 0.9}, "insufficient_candidates"),
])
def test_uncertain_decision_reaches_heavy_fallback(confidence, scores, reason):
    """三个拒收原因均进入第三层，保留来源与失败原因，不能直接产生 DAG 标签。"""
    fast = ModelDecision("coupon", confidence, scores)
    heavy = ModelDecision("faq", 0.95, {"faq": 0.95, "coupon": 0.05})
    router = IntentDecisionOrchestrator(
        SimpleNamespace(classify=lambda _: None), SimpleNamespace(classify=lambda _: fast),
        SimpleNamespace(classify=lambda _: heavy), DecisionPolicy(0.8, 0.1),
        SimpleNamespace(record=lambda *args: None), "intent13-test")
    result = router.decide("合成兜底问题")
    assert result.intent == "faq"
    assert result.source == "router_fallback"
    assert result.fallback_reason == reason


def test_exact_thresholds_are_accepted():
    """等于两个冻结阈值时接受；浮点误差不能让等值分差被误拒收。"""
    result = ModelDecision("coupon", 0.8, {"coupon": 0.55, "faq": 0.45})
    assert DecisionPolicy(0.8, 0.1).evaluate(result) == (True, None)


@pytest.mark.parametrize("choice,probabilities", [
    ("coupon", {"faq": 0.95, "coupon": 0.05}),
    ("coupon", {"faq": 0.95}),
    ("coupon", {"coupon": float("nan"), "faq": 0.1}),
])
def test_invalid_candidate_relationships_are_rejected(choice, probabilities):
    """最终标签不在候选、不是最高项或分数非有限时拒绝，避免错误路由绕过校验。"""
    response = SimpleNamespace(choices={"intent": SimpleNamespace(
        choice=choice, confidence=0.9, probabilities=probabilities)},
        nouls={"is_composite": SimpleNamespace(noul=0.1)})
    with pytest.raises(InvalidModelOutput):
        DecisionModelAdapter(SimpleNamespace(system_one=lambda **kwargs: response), template()).classify("查询优惠券")
