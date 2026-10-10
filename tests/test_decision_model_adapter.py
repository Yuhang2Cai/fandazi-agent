"""验证当前团购意图契约的离线回归，依赖真实模块与受控外部替身。

本次将现行测试输入迁移到团购标签；历史实验脚本和结果保持原版本，不能横向混比。
"""

from pathlib import Path

import pytest

from intent.decision_model_adapter import (
    DecisionModelAdapter,
    InvalidModelOutput,
    build_decision_state,
)
from intent.template_loader import load_intent_template


class FakeChoiceAnswer:
    """模拟 TypeSafe SDK 返回的 ChoiceAnswer 对象。"""

    def __init__(self, choice: str, confidence: float, probabilities: dict[str, float]):
        self.choice = choice
        self.confidence = confidence
        self.probabilities = probabilities


class FakeTypeSafeResult:
    """模拟包含 choices 字典的 TypeSafe SDK 响应。"""

    def __init__(self, answer: FakeChoiceAnswer, complexity: float = 0.10):
        self.choices = {"intent": answer}
        self.nouls = {"is_composite": type("FakeNoulAnswer", (), {"noul": complexity})()}


class FakeTypeSafeClient:
    """记录调用参数，验证适配器使用正确的 SDK 访问方式。"""

    def __init__(self, result: FakeTypeSafeResult):
        self.result = result
        self.calls: list[dict] = []

    def system_one(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


@pytest.fixture
def intent_template():
    """加载项目真实 YAML，确保适配器使用完整的 12 类模板。"""
    return load_intent_template(
        Path(__file__).resolve().parents[1] / "config" / "intent_templates.yaml"
    )


def test_adapter_reads_choice_answer_attributes(intent_template):
    """适配器必须读取 ChoiceAnswer 属性，不能把对象当作字典下标访问。"""
    client = FakeTypeSafeClient(
        FakeTypeSafeResult(
            FakeChoiceAnswer(
                choice="coupon",
                confidence=0.88,
                probabilities={"coupon": 0.88, "faq": 0.07, "group_buy_order": 0.05},
            )
        )
    )

    result = DecisionModelAdapter(client, intent_template).classify("有什么优惠券")

    assert result.intent == "coupon"
    assert result.confidence == 0.88
    assert result.scores["coupon"] == 0.88
    assert not hasattr(result, "is_composite")
    assert client.calls[0]["model"] == "decision-model-preview"
    assert "大众点评类美食 APP" in client.calls[0]["state"]
    assert "有什么优惠券" in client.calls[0]["state"]
    assert set(client.calls[0]["questions"]) == {"intent"}


def test_adapter_returns_composite_as_single_choice(intent_template):
    """复合业务只能由唯一选择标签表达，额外 noul 不参与路由。"""
    client = FakeTypeSafeClient(FakeTypeSafeResult(FakeChoiceAnswer("composite", .9, {"composite": .9, "faq": .1})))
    result = DecisionModelAdapter(client, intent_template).classify("退款并投诉")
    assert result.intent == "composite"
    assert not hasattr(result, "complexity_confidence")


def test_decision_state_prioritizes_business_request_after_greeting():
    """结构化 state 必须明确礼貌开场不能覆盖后续业务请求。"""
    state = build_decision_state("你好，帮我推荐一家川菜馆")

    assert "礼貌问候不增加目标" in state
    assert "两个以上独立业务目标选择 composite" in state
    assert "分类示例" not in state
    assert state.endswith("你好，帮我推荐一家川菜馆")


def test_adapter_rejects_unknown_intent(intent_template):
    """模型返回白名单之外的意图时，适配器必须阻止结果继续流转。"""
    client = FakeTypeSafeClient(
        FakeTypeSafeResult(
            FakeChoiceAnswer("unknown", 0.90, {"unknown": 0.90})
        )
    )

    with pytest.raises(InvalidModelOutput, match="未知意图"):
        DecisionModelAdapter(client, intent_template).classify("随便问问")


def test_adapter_rejects_missing_probability_map(intent_template):
    """缺少候选分数时无法计算分差，必须作为非法模型输出处理。"""
    client = FakeTypeSafeClient(
        FakeTypeSafeResult(FakeChoiceAnswer("group_buy_order", 0.90, None))
    )

    with pytest.raises(InvalidModelOutput, match="probabilities"):
        DecisionModelAdapter(client, intent_template).classify("查询订单")


def test_adapter_does_not_require_complexity_result(intent_template):
    """SDK 没有复合布尔仍合法，防止旧字段要求重新进入生产请求。"""
    client = FakeTypeSafeClient(FakeTypeSafeResult(FakeChoiceAnswer("coupon", .9, {"coupon": .9, "faq": .1})))
    client.result.nouls.clear()
    assert DecisionModelAdapter(client, intent_template).classify("查优惠券").intent == "coupon"
