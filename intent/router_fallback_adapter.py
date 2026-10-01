"""使用原重型客户端执行团购 12 类兜底分类，并严格解析纯 JSON 响应。

提示词依赖共享模板的定义、正反边界例和独立目标复杂度规则。旧标签与非法输出
一律抛出 InvalidFallbackOutput，交由编排器返回 out_of_scope，不机械转换旧标签。
"""

import json
from collections.abc import Mapping
from typing import Any

from intent.models import INTENT_NAMES, IntentTemplate, ModelDecision


class InvalidFallbackOutput(ValueError):
    """表示第三层重型模型返回了无法安全使用的结果。"""


class RouterFallbackAdapter:
    """复用原重型模型，并将其响应转换为 12 类细粒度意图结果。"""

    def __init__(self, llm: Any, template: IntentTemplate):
        """注入模型客户端和模板，方便使用 fake 模型进行离线测试。"""
        self._llm = llm
        self._template = template

    def classify(self, query: str) -> ModelDecision:
        """接收原始 query，调用一次重型模型并返回完整 ModelDecision。

        模型或网络异常向编排器传播；字段缺失、旧标签或非法概率抛 InvalidFallbackOutput。
        """
        # 第三层使用独立提示词，但共享同一份 12 类标签、定义和边界样例。
        response = self._llm.invoke(self._build_prompt(query))
        content = getattr(response, "content", response)
        if not isinstance(content, str) or not content.strip():
            raise InvalidFallbackOutput("模型响应缺少文本内容")

        # 只接受纯 JSON；拒绝 Markdown 代码块和 JSON 前后的解释文本。
        stripped = content.strip()
        if "```" in stripped:
            raise InvalidFallbackOutput("模型响应不能包含 Markdown 代码块")
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise InvalidFallbackOutput("模型响应不是合法 JSON") from exc
        if not isinstance(payload, dict):
            raise InvalidFallbackOutput("模型响应必须是 JSON 对象")

        # 统一读取复杂度和意图字段；第三层必须提供完整契约，才能决定是否进入 DAG。
        is_composite = payload.get("is_composite")
        complexity_confidence = payload.get("complexity_confidence")
        intent = payload.get("intent")
        confidence = payload.get("confidence")
        scores = payload.get("scores")
        if not isinstance(is_composite, bool):
            raise InvalidFallbackOutput("is_composite 必须是布尔值")
        if not isinstance(complexity_confidence, (int, float)) or isinstance(complexity_confidence, bool):
            raise InvalidFallbackOutput("complexity_confidence 必须是数字")
        if not 0 <= float(complexity_confidence) <= 1:
            raise InvalidFallbackOutput("complexity_confidence 必须在 0 到 1 之间")
        if intent not in INTENT_NAMES:
            raise InvalidFallbackOutput(f"未知意图：{intent}")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
            raise InvalidFallbackOutput("confidence 必须是数字")
        if not 0 <= float(confidence) <= 1:
            raise InvalidFallbackOutput("confidence 必须在 0 到 1 之间")
        if not isinstance(scores, Mapping) or not scores:
            raise InvalidFallbackOutput("scores 必须是非空映射")

        # 校验候选标签和分数，保证后续策略可以安全计算最高分和分差。
        normalized_scores: dict[str, float] = {}
        for label, score in scores.items():
            if label not in INTENT_NAMES:
                raise InvalidFallbackOutput(f"未知候选意图：{label}")
            if not isinstance(score, (int, float)) or isinstance(score, bool):
                raise InvalidFallbackOutput(f"候选意图 {label} 的分数不是数字")
            if not 0 <= float(score) <= 1:
                raise InvalidFallbackOutput(f"候选意图 {label} 的分数超出范围")
            normalized_scores[label] = float(score)
        if intent not in normalized_scores:
            raise InvalidFallbackOutput("scores 缺少最终意图的分数")

        # 构造与快模型相同的结果，保留复合状态供下游选择 DAG 或单目标工作流。
        return ModelDecision(
            intent=intent,
            confidence=float(confidence),
            scores=normalized_scores,
            is_composite=is_composite,
            complexity_confidence=float(complexity_confidence),
        )

    def _build_prompt(self, query: str) -> str:
        """将 YAML 中的兜底提示词、标签定义和用户问题拼成模型输入。"""
        system_prompt = self._template.models["fallback"].system_prompt
        if not system_prompt:
            raise InvalidFallbackOutput("fallback 模型缺少 system_prompt")

        # 使用统一的 choice 目录，避免第二层和第三层出现不同的意图边界。
        criteria = self._template.to_choice_question()["criteria"]
        labels = "\n".join(
            f"- {label}: {criteria[label]}" for label in INTENT_NAMES
        )
        return (
            f"{system_prompt}\n\n"
            # 共享复杂度定义，避免重型模型把退款中的多个工具误判成独立目标。
            f"复合目标判断：{json.dumps(self._template.to_complexity_question(), ensure_ascii=False)}\n\n"
            f"可选意图：\n{labels}\n\n"
            f"用户消息：\n{query}\n\n"
            "严格输出 JSON："
            '{"is_composite":false,"complexity_confidence":0.0,"intent":"<intent>",'
            '"confidence":0.0,"scores":{"<intent>":0.0}}'
        )
