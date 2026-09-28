from dataclasses import dataclass
from typing import Literal, Mapping


IntentName = Literal[
    "greeting",
    "chitchat",
    "restaurant_recommendation",
    "dish_recommendation",
    "restaurant_info",
    "review_query",
    "order",
    "coupon",
    "refund_after_sale",
    "complaint",
    "faq",
    "out_of_scope",
]

INTENT_NAMES: tuple[str, ...] = (
    "greeting",
    "chitchat",
    "restaurant_recommendation",
    "dish_recommendation",
    "restaurant_info",
    "review_query",
    "order",
    "coupon",
    "refund_after_sale",
    "complaint",
    "faq",
    "out_of_scope",
)


@dataclass(frozen=True)
class Thresholds:
    confidence: float
    margin: float


@dataclass(frozen=True)
class IntentDefinition:
    name: str
    description: str
    positive_examples: tuple[str, ...]
    negative_examples: tuple[str, ...]
    boundary_examples: tuple[str, ...]


@dataclass(frozen=True)
class ModelPrompt:
    instructions: str | None = None
    system_prompt: str | None = None


@dataclass(frozen=True)
class IntentTemplate:
    version: str
    thresholds: Thresholds
    intents: tuple[IntentDefinition, ...]
    models: Mapping[str, ModelPrompt]

    def to_choice_question(self) -> dict:
        """将共享意图目录转换为 TypeSafe choice 问题所需的结构。"""
        criteria = {
            item.name: (
                f"{item.description}。正例：{'；'.join(item.positive_examples)}。"
                f"反例：{'；'.join(item.negative_examples)}。"
                f"边界例：{'；'.join(item.boundary_examples)}。"
            )
            for item in self.intents
        }
        instructions = self.models["decision"].instructions
        if not instructions:
            raise ValueError("decision 模型缺少 instructions")
        return {
            "type": "choice",
            "instructions": instructions,
            "criteria": criteria,
        }

    def to_complexity_question(self) -> dict:
        """将复合任务判断转换为 TypeSafe SDK 的二元问题。"""
        # 复杂度问题与细粒度意图问题共用同一个 state，但只负责判断是否存在多个独立任务。
        return {
            "type": "noul",
            "instructions": "判断用户请求是否包含两个或以上需要独立执行的任务。",
            "criteria": {
                "true": "包含多个独立业务动作、多个查询目标或明确的先后依赖。",
                "false": "只有一个主要任务；礼貌性问候不算独立任务。",
            },
        }


@dataclass(frozen=True)
class DAGTask:
    """描述一个等待 DAG 执行器处理的后端任务节点。"""

    task_id: str
    intent: str
    tool: str
    depends_on: tuple[str, ...] = ()
    status: str = "pending"


@dataclass(frozen=True)
class DAGPlan:
    """描述复合请求的任务计划；计划由后续 DAG 规划器补全。"""

    plan_id: str
    tasks: tuple[DAGTask, ...] = ()


@dataclass(frozen=True)
class ModelDecision:
    intent: IntentName
    confidence: float
    scores: Mapping[str, float]
    # 第二层和第三层必须同时返回复杂度，避免只得到 intent 却无法决定是否进入 DAG。
    is_composite: bool = False
    complexity_confidence: float = 1.0
    plan: DAGPlan | None = None


@dataclass(frozen=True)
class IntentDecision:
    intent: IntentName
    confidence: float
    scores: Mapping[str, float]
    source: str
    fallback_reason: str | None
    template_version: str
    latency_ms: int
    trace_id: str
    audit_error: str | None = None
    # 统一对外契约：简单请求为 False，复合请求为 True，并可携带待执行的 DAG 计划。
    is_composite: bool = False
    complexity_confidence: float = 1.0
    plan: DAGPlan | None = None
