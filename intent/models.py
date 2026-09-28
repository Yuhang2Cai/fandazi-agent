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
        """Render the shared intent catalog for TypeSafe choice questions."""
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


@dataclass(frozen=True)
class ModelDecision:
    intent: IntentName
    confidence: float
    scores: Mapping[str, float]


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
