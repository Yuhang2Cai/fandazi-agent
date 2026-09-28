from collections.abc import Mapping
from typing import Any

from intent.models import INTENT_NAMES, IntentTemplate, ModelDecision


class InvalidModelOutput(ValueError):
    """表示决策模型返回了无法安全进入路由流程的结果。"""


def build_decision_state(query: str) -> str:
    """为决策模型补充美食 APP 背景和本次用户输入。"""
    # 稳定的分类背景放在 state 前部，让模型先理解任务再解释用户短句。
    return (
        "应用背景：你正在为大众点评类美食 APP 进行用户意图识别。\n"
        "当前任务：识别用户当前消息的主要真实需求，并从给定的 12 个意图中选择一个。\n"
        "特别注意：问候语只是礼貌性开场时，不要将其判为 greeting；"
        "如果问候后包含推荐餐厅、查询订单、退款等业务请求，必须按后面的真实业务请求分类。\n"
        f"用户当前输入：\n{query}"
    )


class DecisionModelAdapter:
    """把 TypeSafe SDK 的决策模型响应转换为统一的 ModelDecision。"""

    def __init__(self, client: Any, template: IntentTemplate):
        """注入 SDK 客户端和已校验的 YAML 模板，便于单元测试替换客户端。"""
        self._client = client
        self._template = template

    def classify(self, query: str) -> ModelDecision:
        """一次调用同时判断复合状态、主意图、置信度和候选分数。"""
        # 一次请求包含两个命名问题，保证复杂度和意图使用同一个用户 state，减少延迟和成本。
        result = self._client.system_one(
            model="decision-model-preview",
            state=build_decision_state(query),
            questions={
                "is_composite": self._template.to_complexity_question(),
                "intent": self._template.to_choice_question(),
            },
        )

        # SDK 返回的 ChoiceAnswer/NoulAnswer 都是对象，必须通过属性访问，不能使用下标读取字段。
        try:
            complexity_answer = result.nouls["is_composite"]
            answer = result.choices["intent"]
            raw_complexity = float(complexity_answer.noul)
            choice = answer.choice
            confidence = float(answer.confidence)
            probabilities = answer.probabilities
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise InvalidModelOutput("决策模型缺少有效的 is_composite 或 intent 结果") from exc

        # noul 表示“为 true”的概率；取正反两侧较大值作为复杂度判断置信度。
        if not 0 <= raw_complexity <= 1:
            raise InvalidModelOutput("is_composite 概率必须在 0 到 1 之间")
        is_composite = raw_complexity >= 0.5
        complexity_confidence = max(raw_complexity, 1 - raw_complexity)

        # 只允许 YAML 中声明的意图继续流转，防止模型生成未注册的路由标签。
        if choice not in INTENT_NAMES:
            raise InvalidModelOutput(f"未知意图：{choice}")
        if not 0 <= confidence <= 1:
            raise InvalidModelOutput("confidence 必须在 0 到 1 之间")

        # 候选分数用于计算分差和后续审计；缺失或包含非法键值时不能进入策略判断。
        if not isinstance(probabilities, Mapping) or not probabilities:
            raise InvalidModelOutput("probabilities 必须是非空映射")
        scores: dict[str, float] = {}
        for label, score in probabilities.items():
            if label not in INTENT_NAMES:
                raise InvalidModelOutput(f"未知候选意图：{label}")
            try:
                numeric_score = float(score)
            except (TypeError, ValueError) as exc:
                raise InvalidModelOutput(f"候选意图 {label} 的分数不是数字") from exc
            if not 0 <= numeric_score <= 1:
                raise InvalidModelOutput(f"候选意图 {label} 的分数超出范围")
            scores[label] = numeric_score

        return ModelDecision(
            intent=choice,
            confidence=confidence,
            scores=scores,
            is_composite=is_composite,
            complexity_confidence=complexity_confidence,
        )
