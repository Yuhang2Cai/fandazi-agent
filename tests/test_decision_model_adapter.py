from pathlib import Path

import pytest

from intent.decision_model_adapter import DecisionModelAdapter, InvalidModelOutput
from intent.template_loader import load_intent_template


class FakeChoiceAnswer:
    """模拟 TypeSafe SDK 返回的 ChoiceAnswer 对象。"""

    def __init__(self, choice: str, confidence: float, probabilities: dict[str, float]):
        self.choice = choice
        self.confidence = confidence
        self.probabilities = probabilities


class FakeTypeSafeResult:
    """模拟包含 choices 字典的 TypeSafe SDK 响应。"""

    def __init__(self, answer: FakeChoiceAnswer):
        self.choices = {"intent": answer}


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
                probabilities={"coupon": 0.88, "faq": 0.07, "order": 0.05},
            )
        )
    )

    result = DecisionModelAdapter(client, intent_template).classify("有什么优惠券")

    assert result.intent == "coupon"
    assert result.confidence == 0.88
    assert result.scores["coupon"] == 0.88
    assert client.calls[0]["model"] == "decision-model-preview"
    assert client.calls[0]["state"] == "有什么优惠券"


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
        FakeTypeSafeResult(FakeChoiceAnswer("order", 0.90, None))
    )

    with pytest.raises(InvalidModelOutput, match="probabilities"):
        DecisionModelAdapter(client, intent_template).classify("查询订单")
