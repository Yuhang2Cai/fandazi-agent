"""定义团购三层意图识别的共享标签、模板和结果契约。

配置加载、TypeSafe、重型兜底与 LangGraph 使用十三类入口，DAG 只使用九类业务标签。
分类结果只携带一个意图；composite 的目标及依赖交给独立 Planner 拆解。
"""

from dataclasses import dataclass
from typing import Literal, Mapping


# 标签表示团购业务目标，套餐推荐不包括旧菜品推荐，订单不包括外卖配送。
IntentName = Literal[
    "greeting",
    "chitchat",
    "store_recommendation",
    "deal_recommendation",
    "store_info",
    "review_query",
    "group_buy_order",
    "coupon",
    "refund_after_sale",
    "complaint",
    "faq",
    "out_of_scope",
    "composite",
]

# 稳定顺序用于模型候选、配置完整性及 DAG 白名单校验，旧标签不会自动重命名。
INTENT_NAMES: tuple[str, ...] = (
    "greeting",
    "chitchat",
    "store_recommendation",
    "deal_recommendation",
    "store_info",
    "review_query",
    "group_buy_order",
    "coupon",
    "refund_after_sale",
    "complaint",
    "faq",
    "out_of_scope",
    "composite",
)

# 入口与任务目录分开，防止递归 composite 或把闲聊规划为工具任务。
BUSINESS_TASK_INTENTS: tuple[str, ...] = tuple(
    name for name in INTENT_NAMES if name not in {"greeting", "chitchat", "out_of_scope", "composite"}
)


@dataclass(frozen=True)
class Thresholds:
    """保存唯一标签的置信度门槛与候选分差门槛，由加载器校验概率范围。"""

    confidence: float
    margin: float


@dataclass(frozen=True)
class IntentDefinition:
    """保存一个标签的业务职责与正例、反例和边界例，供两层模型共享。"""

    name: str
    description: str
    positive_examples: tuple[str, ...]
    negative_examples: tuple[str, ...]
    boundary_examples: tuple[str, ...]


@dataclass(frozen=True)
class ModelPrompt:
    """保存分类模型提示词；快模型读取 instructions，重型读取 system_prompt。"""

    instructions: str | None = None
    system_prompt: str | None = None
    # 最终边界复核位于完整标签目录之后、用户原文之前，避免长目录稀释关键判定顺序。
    boundary_checklist: str | None = None
    # 第三层输出说明独立于业务定义，便于只修格式的消融；缺省时保留旧模板兼容。
    output_instructions: str | None = None
    # 快模型曾在这些语义边界高置信误判；由服务明确收紧接受策略，仍调用原重型层兜底。
    require_fallback_intents: tuple[str, ...] = ()


@dataclass(frozen=True)
class IntentTemplate:
    """保存已完整校验的版本、阈值、十三类定义及两个模型的提示词配置。"""

    version: str
    thresholds: Thresholds
    intents: tuple[IntentDefinition, ...]
    models: Mapping[str, ModelPrompt]

    def to_choice_question(self) -> dict:
        """返回 TypeSafe 选择问题；不修改模板，提示词缺失时抛出 ValueError。"""
        # 正反例与边界例一并送入分类器，避免两个模型仅共享名称却理解不同业务边界。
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
        # 快、重模型共享同一份终态复核，避免快模型在高置信度误判后提前结束路由。
        # 复核只从已校验模板读取，不在适配器或 SDK 装配层维护第二套业务规则。
        shared_checklist = self.models["fallback"].boundary_checklist
        if shared_checklist:
            instructions = f"{instructions}\n\n最终边界复核：\n{shared_checklist}"
        return {
            "type": "choice",
            "instructions": instructions,
            "criteria": criteria,
        }



@dataclass(frozen=True)
class ModelDecision:
    """保存各层分类输出；本地结果附带规则审计，模型结果只返回单标签。"""

    intent: IntentName
    confidence: float
    scores: Mapping[str, float]
    # 第一层命中时记录规则和清洗信息；模型层结果保持默认值，避免改变既有调用方。
    rule_version: str | None = None
    normalized_query: str | None = None
    cleaning_events: tuple[str, ...] = ()
    lossy_cleanup: bool = False


@dataclass(frozen=True)
class IntentDecision:
    """保存服务可消费的最终路由结果、版本和追踪信息；审计异常只影响 audit_error。"""

    intent: IntentName
    confidence: float
    scores: Mapping[str, float]
    source: str
    fallback_reason: str | None
    template_version: str
    latency_ms: int
    trace_id: str
    audit_error: str | None = None
    # 保留第一层的确定性规则审计字段，便于观察清洗和规则命中质量。
    rule_version: str | None = None
    normalized_query: str | None = None
    cleaning_events: tuple[str, ...] = ()
    lossy_cleanup: bool = False

    @property
    def execution_mode(self) -> str:
        """从唯一标签派生展示值，不保存第二份可修改的路由状态。"""
        return "dag" if self.intent == "composite" else "single_intent"
