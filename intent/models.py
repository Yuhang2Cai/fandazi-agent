"""定义团购三层意图识别的共享标签、模板和结果契约。

配置加载、TypeSafe、重型兜底、LangGraph 与 DAG 均使用本模块的 12 类标签。
分类结果只携带主意图与独立目标复杂度，不包含计划或业务工具执行结果。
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
)


@dataclass(frozen=True)
class Thresholds:
    """保存意图及复杂度置信度门槛、候选分差门槛，由加载器校验概率范围。"""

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


@dataclass(frozen=True)
class IntentTemplate:
    """保存已完整校验的版本、阈值、12 类定义及两个模型的提示词配置。"""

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
        return {
            "type": "choice",
            "instructions": instructions,
            "criteria": criteria,
        }

    def to_complexity_question(self) -> dict:
        """返回按独立目标数量判断复杂度的二元问题，不按所需工具数量拆分。"""
        # 复杂度问题与细粒度意图问题共用同一个 state，但只负责判断是否存在多个独立任务。
        return {
            "type": "noul",
            "instructions": "判断团购请求是否包含两个或以上独立目标；不要按工具调用数判断。",
            "criteria": {
                "true": "存在多个可分别交付的目标，例如推荐门店并查询优惠券，或退款同时投诉。",
                "false": (
                    "只有一个主要目标；礼貌性问候不算目标。购买需要查询、报价、确认等多个工具，"
                    "退款需要查券、选券、填原因、准备、确认、提交，仍属于单目标。"
                    "查询门店后推荐其套餐也可只是一次套餐选择目标，不能仅凭先后依赖判复合。"
                ),
            },
        }


@dataclass(frozen=True)
class ModelDecision:
    """保存各层分类输出；本地结果附带规则审计，模型结果附带复杂度置信度。"""

    intent: IntentName
    confidence: float
    scores: Mapping[str, float]
    # 第二层和第三层必须同时返回复杂度，避免只得到 intent 却无法决定是否进入 DAG。
    is_composite: bool = False
    complexity_confidence: float = 1.0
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
    # 统一对外契约：简单请求为 False，复合请求为 True；执行计划由独立 DAG 模块负责。
    is_composite: bool = False
    complexity_confidence: float = 1.0
    # 保留第一层的确定性规则审计字段，便于观察清洗和规则命中质量。
    rule_version: str | None = None
    normalized_query: str | None = None
    cleaning_events: tuple[str, ...] = ()
    lossy_cleanup: bool = False
    execution_mode: str = "single_intent"
