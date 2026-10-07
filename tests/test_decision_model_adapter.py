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
    assert result.is_composite is False
    assert result.complexity_confidence == 0.90
    assert client.calls[0]["model"] == "decision-model-preview"
    assert "大众点评类美食 APP" in client.calls[0]["state"]
    assert "有什么优惠券" in client.calls[0]["state"]
    assert set(client.calls[0]["questions"]) == {"is_composite", "intent"}


def test_adapter_returns_composite_flag_from_named_noul(intent_template):
    """复合请求必须从命名 noul 问题读取 is_composite，而不是猜测主意图。"""
    client = FakeTypeSafeClient(
        FakeTypeSafeResult(
            FakeChoiceAnswer(
                choice="store_recommendation",
                confidence=0.91,
                probabilities={"store_recommendation": 0.91, "review_query": 0.05},
            ),
            complexity=0.87,
        )
    )

    result = DecisionModelAdapter(client, intent_template).classify(
        "推荐一家餐厅，再帮我看看评价"
    )

    assert result.is_composite is True
    assert result.complexity_confidence == 0.87


def test_decision_state_prioritizes_business_request_after_greeting():
    """结构化 state 必须明确礼貌开场不能覆盖后续业务请求。"""
    state = build_decision_state("你好，帮我推荐一家川菜馆")

    assert "礼貌性开场" in state
    assert "必须按后面的真实业务请求分类" in state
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


def test_adapter_rejects_missing_complexity_result(intent_template):
    """缺少复杂度命名结果时必须回退，避免复合请求被错误当成单意图。"""
    client = FakeTypeSafeClient(
        FakeTypeSafeResult(
            FakeChoiceAnswer("group_buy_order", 0.90, {"group_buy_order": 0.90}),
        )
    )
    del client.result.nouls["is_composite"]

    with pytest.raises(InvalidModelOutput, match="is_composite"):
        DecisionModelAdapter(client, intent_template).classify("查询订单")
