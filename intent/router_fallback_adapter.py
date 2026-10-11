"""原重型模型十三类兜底：共享目录与边界，只接受单标签纯 JSON。"""
import json
from typing import Any
from intent.decision_model_adapter import InvalidModelOutput, validate_scores
from intent.models import INTENT_NAMES, IntentTemplate, ModelDecision

class InvalidFallbackOutput(ValueError):
    """表示最后一层分类无法安全采用的稳定异常。"""

class RouterFallbackAdapter:
    """结构异常交编排器返回 out_of_scope，不改变目标或扩大执行权限。"""
    def __init__(self, llm: Any, template: IntentTemplate):
        """注入原重型模型和同一十三类模板。"""
        self._llm, self._template = llm, template

    def classify(self, query: str,context=None) -> ModelDecision:
        """调用一次并校验 JSON；可选同快照上下文分别计量，不追加第三层置信度门槛。"""
        if context is None:
            # 旧接口与测试替身只接受字符串，未启用上下文时保持完全相同调用。
            response = self._llm.invoke(self._build_prompt(query))
        else:
            # 包含模型实际默认参数和完整分类模板，渲染后只发送这一份已计量结构。
            defaults=dict(getattr(self._llm,'_default_params',{}))
            if not defaults.get('model'):raise InvalidFallbackOutput('重型模型缺少可核对的真实模型名')
            request=context.render('heavy_classify',query,{**defaults,'messages':[{'role':'user','content':self._build_prompt('')}]})
            messages=request.pop('messages')
            response=self._llm.invoke(messages,**request)
        content = getattr(response, "content", response)
        if not isinstance(content, str) or not content.strip() or "```" in content:
            raise InvalidFallbackOutput("模型必须返回纯 JSON 文本")
        # 输入校验：字段必须精确符合新契约，旧复合布尔不作为隐藏路由条件。
        try:
            payload = json.loads(content)
            if not isinstance(payload, dict) or set(payload) != {"intent", "confidence", "scores"}:
                raise InvalidFallbackOutput("模型字段不符合单标签契约")
            scores = validate_scores(payload["intent"], payload["confidence"], payload["scores"])
        except (json.JSONDecodeError, InvalidModelOutput) as error:
            raise InvalidFallbackOutput("模型分类结构或候选非法") from error
        return ModelDecision(payload["intent"], float(payload["confidence"]), scores)

    def _build_prompt(self, query: str) -> str:
        """用唯一 YAML 目录拼接提示词，用户原文只作为待分类内容。"""
        prompt = self._template.models["fallback"].system_prompt
        if not prompt:
            raise InvalidFallbackOutput("fallback 模型缺少 system_prompt")
        criteria = self._template.to_choice_question()["criteria"]
        labels = "\n".join(f"- {name}: {criteria[name]}" for name in INTENT_NAMES)
        # 输出格式与业务边界分开渲染；例子的目录来自共享定义，不维护第二套标签名称。
        output = self._template.models["fallback"].output_instructions
        if output is None:
            # 旧配置保留旧示范，供已有调用者兼容；B1/B2 必须显式配置新说明。
            output = '严格输出 JSON：{"intent":"<intent>","confidence":0.0,"scores":{"<intent>":0.0}}'
        else:
            # 固定数值只用于展示序列化形状，不参与模型结果补齐、置信度校准或路由。
            example_scores = {name: .001 for name in INTENT_NAMES}
            example_scores.update(composite=.90, group_buy_order=.04, coupon=.03, faq=.02, out_of_scope=.002)
            example = json.dumps({"intent": "composite", "confidence": .90, "scores": example_scores}, ensure_ascii=False)
            # 仅替换已知占位符，避免普通 JSON 花括号被格式化器误当变量。
            output = output.replace("{allowed_labels}", ", ".join(INTENT_NAMES)).replace("{output_example}", example)
        return f"{prompt}\n可选意图：\n{labels}\n用户消息：\n{query}\n{output}"
