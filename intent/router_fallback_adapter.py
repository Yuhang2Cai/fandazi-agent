"""原重型模型十三类兜底：共享目录与边界，只接受单标签纯 JSON。"""
import json
from typing import Any
from intent.decision_model_adapter import InvalidModelOutput, validate_scores
from intent.models import INTENT_NAMES, IntentTemplate, ModelDecision
from service.telemetry import capture_model_usage

class InvalidFallbackOutput(ValueError):
    """表示最后一层分类无法安全采用的稳定异常。"""

class RouterFallbackAdapter:
    """结构异常交编排器返回 out_of_scope，不改变目标或扩大执行权限。"""
    def __init__(self, llm: Any, template: IntentTemplate):
        """注入原重型模型和同一十三类模板。"""
        self._llm, self._template = llm, template

    def classify(self, query: str,context=None) -> ModelDecision:
        """调用一次并校验 JSON；可选同快照上下文分别计量，不追加第三层置信度门槛。"""
        # 分类规则与用户原文使用不同聊天角色，防止正文覆盖受控目录或被误解成额外说明。
        # 两条消息仍属于同一次模型调用，不引入重试、投票或隐藏分类请求。
        system_message = {"role": "system", "content": self._build_system_prompt()}
        if context is None:
            # 无上下文调用也显式区分受控 system 说明和不可信 user 原文。
            response = self._llm.invoke([system_message, {"role": "user", "content": query}])
        else:
            # 包含模型实际默认参数和完整分类模板，渲染后只发送这一份已计量结构。
            defaults=dict(getattr(self._llm,'_default_params',{}))
            if not defaults.get('model'):raise InvalidFallbackOutput('重型模型缺少可核对的真实模型名')
            request=context.render('heavy_classify',query,{**defaults,'messages':[system_message]})
            messages=request.pop('messages')
            response=self._llm.invoke(messages,**request)
        # JSON解析或候选校验失败也已经消费这次响应，usage不能随领域转换丢弃。
        capture_model_usage(response)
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

    def _build_system_prompt(self) -> str:
        """用唯一 YAML 目录拼接 system 提示；用户原文由独立 user 消息承载。"""
        fallback_prompt = self._template.models["fallback"]
        prompt = fallback_prompt.system_prompt
        if not prompt:
            raise InvalidFallbackOutput("fallback 模型缺少 system_prompt")
        criteria = self._template.to_choice_question()["criteria"]
        labels = "\n".join(f"- {name}: {criteria[name]}" for name in INTENT_NAMES)
        # 复核清单由唯一 YAML 配置提供，并放在长标签目录之后、用户原文之前；这样既不在
        # 适配器硬编码业务边界，也不会让用户消息被误当成覆盖系统判定顺序的说明。
        checklist = fallback_prompt.boundary_checklist
        checklist_block = f"\n最终边界复核：\n{checklist}" if checklist else ""
        # 输出格式与业务边界分开渲染；例子的目录来自共享定义，不维护第二套标签名称。
        output = fallback_prompt.output_instructions
        if output is None:
            # 旧配置保留旧示范，供已有调用者兼容；B1/B2 必须显式配置新说明。
            output = '严格输出 JSON：{"intent":"<intent>","confidence":0.0,"scores":{"<intent>":0.0}}'
        else:
            # 格式示意使用明显的非答案占位符。这里不能选任一真实标签并给出高分，否则紧邻
            # 用户消息的结构说明会成为额外分类示例，尤其会把单目标稳定推向 composite。
            example = (
                '{"intent":"<一个允许入口标签>","confidence":<0到1数值>,'
                '"scores":{"<同一个所选标签>":<0到1数值>,'
                '"<另一个允许入口标签>":<0到1数值>}}'
            )
            # 仅替换已知占位符，避免普通 JSON 花括号被格式化器误当变量。
            output = output.replace("{allowed_labels}", ", ".join(INTENT_NAMES)).replace("{output_example}", example)
        return f"{prompt}\n可选意图：\n{labels}{checklist_block}\n{output}"
