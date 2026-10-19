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
    assert "最终标签必须出现在最高候选位置" in model.prompt[0]["content"]


def test_heavy_prompt_places_terminal_result_checklist_next_to_user_message(tmp_path):
    """重型分类前必须再次核终态结果，防止长目录稀释单目标与复合目标边界。

    检查表只描述可泛化的判定步骤：前置取证应并入终态目标，同类批量仍是单目标，
    无可信指代不得补对象，轻量陪伴写作属于闲聊。测试同时锁定检查表位于标签目录之后、
    用户原文之前，避免后续新增目录时再次把关键边界推离待分类消息。
    """
    template = template_with_output(tmp_path, "只输出合法 JSON。")
    model = CapturedModel('{"intent":"chitchat","confidence":0.9,"scores":{"chitchat":0.9}}')

    RouterFallbackAdapter(model, template).classify("测试合成请求")

    prompt = model.prompt[0]["content"]
    assert prompt.index("最终边界复核") > prompt.index("可选意图")
    assert "为终态结果定位、核验或补齐必要对象" in prompt
    assert "同一种查询或操作作用于多个对象" in prompt
    assert "缺少可信上下文的指代" in prompt
    assert "祝福、鼓励、简单创意文字" in prompt


def test_output_shape_example_does_not_prime_a_business_label(tmp_path):
    """格式示意不得把某个真实标签写成高分答案，防止结构说明改变业务分类倾向。"""
    template = load_intent_template(ROOT / "config/intent_templates.yaml")
    model = CapturedModel('{"intent":"store_info","confidence":0.9,"scores":{"store_info":0.9}}')

    RouterFallbackAdapter(model, template).classify("查询两个对象的同一种门店信息")

    # 只检查 system 角色中的输出契约；用户原文已在独立 user 角色中传输。
    output_contract = model.prompt[0]["content"]
    assert '"intent": "composite"' not in output_contract
    assert '"intent":"<一个允许入口标签>"' in output_contract
    assert '"scores":{"<同一个所选标签>"' in output_contract


def test_heavy_rules_and_user_query_use_separate_chat_roles(tmp_path):
    """分类规则必须使用 system 角色，原始用户消息必须单独使用 user 角色。"""
    template = load_intent_template(ROOT / "config/intent_templates.yaml")
    model = CapturedModel('{"intent":"group_buy_order","confidence":0.9,"scores":{"group_buy_order":0.9}}')

    RouterFallbackAdapter(model, template).classify("先核验必要对象，再完成同一个最终目标")

    assert isinstance(model.prompt, list)
    assert [message["role"] for message in model.prompt] == ["system", "user"]
    assert "最终边界复核" in model.prompt[0]["content"]
    assert "先核验必要对象" not in model.prompt[0]["content"]
    assert model.prompt[1]["content"] == "先核验必要对象，再完成同一个最终目标"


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
