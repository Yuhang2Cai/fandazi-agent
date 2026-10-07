"""验证团购重型分类解析与非法响应回退，所有模型响应均为离线合成数据。"""

from pathlib import Path

import pytest

from intent.router_fallback_adapter import InvalidFallbackOutput, RouterFallbackAdapter
from intent.template_loader import load_intent_template


class FakeChatResponse:
    """模拟 LangChain 模型返回的文本响应。"""

    def __init__(self, content: str):
        self.content = content


class FakeChatModel:
    """记录提示词并返回预先配置的响应，避免测试调用真实模型。"""

    def __init__(self, content: str):
        self.content = content
        self.prompts: list[str] = []

    def invoke(self, prompt: str) -> FakeChatResponse:
        self.prompts.append(prompt)
        return FakeChatResponse(self.content)


@pytest.fixture
def fallback_template():
    """加载包含 12 类意图和兜底提示词的真实模板。"""
    return load_intent_template(
        Path(__file__).resolve().parents[1] / "config" / "intent_templates.yaml"
    )


def test_fallback_parses_fine_grained_json(fallback_template):
    """第三层应将合法 JSON 转换为统一的细粒度模型结果。"""
    llm = FakeChatModel(
        '{"is_composite":true,"complexity_confidence":0.91,'
        '"intent":"refund_after_sale","confidence":0.86,'
        '"scores":{"refund_after_sale":0.86,"complaint":0.10}}'
    )

    # 具体团购券退款与独立投诉构成复合目标，不依赖旧外卖餐损语义。
    result = RouterFallbackAdapter(llm, fallback_template).classify("申请团购券退款并投诉门店")

    assert result.intent == "refund_after_sale"
    assert result.confidence == 0.86
    assert result.is_composite is True
    assert result.complexity_confidence == 0.91
    assert result.scores["complaint"] == 0.10
    assert "refund_after_sale" in llm.prompts[0]
    assert "申请团购券退款并投诉门店" in llm.prompts[0]


@pytest.mark.parametrize(
    "content",
    [
        "1",
        "order",
        '{"intent":"unknown","confidence":0.90,"scores":{"unknown":0.90}}',
        '{"is_composite":true,"intent":"order","confidence":0.90,"scores":{"order":0.90}}',
        '```json\n{"intent":"order"}\n```',
    ],
)
def test_fallback_rejects_old_or_invalid_output(content, fallback_template):
    """第三层必须拒绝旧三分类、未知标签和 Markdown 包裹结果。"""
    with pytest.raises(InvalidFallbackOutput):
        RouterFallbackAdapter(FakeChatModel(content), fallback_template).classify("查询")


def test_fallback_rejects_out_of_range_score(fallback_template):
    """候选分数超出概率范围时，不能生成可用的意图结果。"""
    content = (
        '{"is_composite":false,"complexity_confidence":0.95,'
        '"intent":"group_buy_order","confidence":0.90,'
        '"scores":{"group_buy_order":1.20,"faq":0.05}}'
    )

    with pytest.raises(InvalidFallbackOutput, match="分数"):
        RouterFallbackAdapter(FakeChatModel(content), fallback_template).classify("查询")


def test_fallback_rejects_missing_complexity_fields(fallback_template):
    """第三层缺少复合状态时不能只返回单意图结果。"""
    content = (
        '{"intent":"group_buy_order","confidence":0.90,'
        '"scores":{"group_buy_order":0.90,"faq":0.05}}'
    )

    with pytest.raises(InvalidFallbackOutput, match="is_composite"):
        RouterFallbackAdapter(FakeChatModel(content), fallback_template).classify("查询")
