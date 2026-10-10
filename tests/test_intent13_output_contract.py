"""验证配置驱动的第三层输出说明及既有严格校验，防止自动补分数掩盖错误。

网络模型是外部依赖，测试用可记录输入的替身；模板加载、提示渲染和响应解析均真实执行。
"""
import dataclasses
import json
from pathlib import Path

import pytest
import yaml

from intent.router_fallback_adapter import InvalidFallbackOutput, RouterFallbackAdapter
from intent.template_loader import load_intent_template

ROOT = Path(__file__).resolve().parents[1]


class CapturedModel:
    """替代模型网络，只返回预定文本；实际适配器负责构造和校验结果。"""
    def __init__(self, response):
        """保存离线响应及最后输入，不持有凭据或触发网络请求。"""
        self.response, self.prompt = response, None

    def invoke(self, prompt):
        """记录真实传入的提示词，返回调用者指定的文本。"""
        self.prompt = prompt
        return self.response


def template_with_output(tmp_path, value):
    """向真实模板写入待检字段，验证加载器是否保留或拒绝输出说明。"""
    raw = yaml.safe_load((ROOT / "config/intent_templates.yaml").read_text(encoding="utf8"))
    raw["models"]["fallback"]["output_instructions"] = value
    path = tmp_path / "template.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf8")
    return load_intent_template(path)


def test_configured_contract_reaches_actual_model_input(tmp_path):
    """加载器或适配器丢弃说明时失败，防止 YAML 中写了规范却从未发给模型。"""
    template = template_with_output(tmp_path, "只输出三个字段；最终标签必须出现在最高候选位置。")
    model = CapturedModel('{"intent":"composite","confidence":0.9,"scores":{"composite":0.9,"faq":0.1}}')
    result = RouterFallbackAdapter(model, template).classify("查询两个独立结果")
    assert result.intent == "composite"
    assert "最终标签必须出现在最高候选位置" in model.prompt


@pytest.mark.parametrize("value", [None, "", "  ", 7, {"intent": "composite"}])
def test_loader_rejects_invalid_output_instructions(tmp_path, value):
    """输出说明存在却非法时必须拒绝配置，不能静默退回含糊示例。"""
    with pytest.raises(ValueError, match="output_instructions"):
        template_with_output(tmp_path, value)


def test_third_layer_keeps_legal_partial_scores(tmp_path):
    """第三层合法单候选仍接受，防止误加第二层的候选数量和置信度门槛。"""
    template = template_with_output(tmp_path, "纯 JSON，所选标签须包含在候选中。")
    result = RouterFallbackAdapter(CapturedModel('{"intent":"coupon","confidence":0.1,"scores":{"coupon":0.4}}'), template).classify("查优惠券")
    assert result.intent == "coupon" and result.confidence == .1 and result.scores == {"coupon": .4}


@pytest.mark.parametrize("payload", [
    {"intent": "composite", "confidence": .9, "scores": {"coupon": .9, "group_buy_order": .1}},
    {"intent": "composite", "confidence": .9, "scores": {"composite": .2, "coupon": .8}},
    {"intent": "composite", "confidence": .9, "scores": {"composite": True}},
    {"intent": "composite", "confidence": .9, "scores": {"composite": "0.9"}},
    {"intent": "composite", "confidence": .9, "scores": {"composite": .9, "unknown": .1}},
    {"intent": "composite", "confidence": .9, "scores": {"composite": .9}, "isComposite": True},
])
def test_contract_fix_never_repairs_illegal_scores(tmp_path, payload):
    """配置说明不会把非法模型响应修成成功结果，防止缺标签或旧布尔绕过路由约束。"""
    template = template_with_output(tmp_path, "输出必须符合既有严格候选约束。")
    with pytest.raises(InvalidFallbackOutput):
        RouterFallbackAdapter(CapturedModel(json.dumps(payload)), template).classify("测试合成请求")
