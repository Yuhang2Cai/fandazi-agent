from collections.abc import Mapping
from typing import Any

from intent.models import INTENT_NAMES, IntentTemplate, ModelDecision


_DECISION_FEW_SHOT = (
    "分类示例：\n"
    "用户：你好\n"
    "意图：greeting\n"
    "说明：纯问候，没有其他请求。\n\n"
    "用户：你好，帮我推荐一家川菜馆\n"
    "意图：restaurant_recommendation\n"
    "说明：你好只是礼貌性开场，真实需求是推荐餐厅。\n\n"
    "用户：嗨，帮我查一下订单\n"
    "意图：order\n"
    "说明：嗨不改变后面的订单查询意图。\n\n"
    "用户：给我讲个笑话\n"
    "意图：chitchat\n"
    "说明：这是普通闲聊，不是问候。\n\n"
    "用户：帮我写一段代码\n"
    "意图：out_of_scope\n"
    "说明：不属于大众点评美食 APP 的平台能力。\n\n"
    "用户：附近有什么好吃的早餐店\n"
    "意图：restaurant_recommendation\n"
    "说明：询问的是餐厅，不是具体菜品。"
)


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
        f"{_DECISION_FEW_SHOT}\n\n"
        f"用户当前输入：\n{query}"
    )


class DecisionModelAdapter:
    """把 TypeSafe SDK 的决策模型响应转换为统一的 ModelDecision。"""

    def __init__(self, client: Any, template: IntentTemplate):
        """注入 SDK 客户端和已校验的 YAML 模板，便于单元测试替换客户端。"""
        self._client = client
        self._template = template

    def classify(self, query: str) -> ModelDecision:
        """调用 decision-model-preview，并校验意图、置信度和候选分数。"""
        # 模板负责提供 12 类意图和边界示例，适配器只负责填入本次用户输入。
        result = self._client.system_one(
            model="decision-model-preview",
            state=build_decision_state(query),
            questions={"intent": self._template.to_choice_question()},
        )

        # ChoiceAnswer 是对象而不是字典，必须通过 choices 取出后访问其属性。
        try:
            answer = result.choices["intent"]
            choice = answer.choice
            confidence = float(answer.confidence)
            probabilities = answer.probabilities
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise InvalidModelOutput("决策模型缺少有效的 intent 结果") from exc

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
        )
