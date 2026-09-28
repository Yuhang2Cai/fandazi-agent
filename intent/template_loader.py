from pathlib import Path
from typing import Any

import yaml

from intent.models import (
    INTENT_NAMES,
    IntentDefinition,
    IntentTemplate,
    ModelPrompt,
    Thresholds,
)


def load_intent_template(path: Path) -> IntentTemplate:
    """Load and validate the versioned intent catalog from YAML."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("模板根节点必须是对象")

    version = _required_text(raw, "version")
    thresholds = _load_thresholds(raw.get("thresholds"))
    intents = _load_intents(raw.get("intents"))
    models = _load_models(raw.get("models"))
    return IntentTemplate(version, thresholds, intents, models)


def _required_text(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"模板缺少有效的 {key}")
    return value.strip()


def _load_thresholds(raw: Any) -> Thresholds:
    if not isinstance(raw, dict):
        raise ValueError("模板缺少 thresholds")
    confidence = _threshold_value(raw, "confidence")
    margin = _threshold_value(raw, "margin")
    return Thresholds(confidence=confidence, margin=margin)


def _threshold_value(data: dict[str, Any], key: str) -> float:
    value = data.get(key)
    if not isinstance(value, (int, float)) or not 0 <= float(value) <= 1:
        raise ValueError(f"threshold {key} 必须在 0 到 1 之间")
    return float(value)


def _load_intents(raw: Any) -> tuple[IntentDefinition, ...]:
    if not isinstance(raw, list):
        raise ValueError("intents 必须是列表")

    definitions: list[IntentDefinition] = []
    names: list[str] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("每个意图必须是对象")
        name = _required_text(item, "name")
        if name in names:
            raise ValueError(f"意图名称重复：{name}")
        if name not in INTENT_NAMES:
            raise ValueError(f"未知意图：{name}")
        names.append(name)

    if set(names) != set(INTENT_NAMES):
        raise ValueError("intents 必须完整覆盖 12 个意图")
    if len(names) != len(INTENT_NAMES):
        raise ValueError(f"intents 必须包含 {len(INTENT_NAMES)} 个意图")

    for item in raw:
        name = item["name"]
        description = _required_text(item, "description")
        positive = _examples(item, "positive_examples", minimum=6)
        negative = _examples(item, "negative_examples", minimum=3)
        boundary = _examples(item, "boundary_examples", minimum=2)
        definitions.append(IntentDefinition(name, description, positive, negative, boundary))
    return tuple(definitions)


def _examples(data: dict[str, Any], key: str, minimum: int) -> tuple[str, ...]:
    values = data.get(key)
    if (
        not isinstance(values, list)
        or len(values) < minimum
        or not all(isinstance(x, str) and x.strip() for x in values)
    ):
        raise ValueError(f"意图的 {key} 至少需要 {minimum} 条有效样例")
    return tuple(value.strip() for value in values)


def _load_models(raw: Any) -> dict[str, ModelPrompt]:
    if not isinstance(raw, dict):
        raise ValueError("模板缺少 models")
    decision = raw.get("decision")
    fallback = raw.get("fallback")
    if not isinstance(decision, dict) or not isinstance(decision.get("instructions"), str):
        raise ValueError("decision 模型缺少 instructions")
    if not isinstance(fallback, dict) or not isinstance(fallback.get("system_prompt"), str):
        raise ValueError("fallback 模型缺少 system_prompt")
    return {
        "decision": ModelPrompt(instructions=decision["instructions"].strip()),
        "fallback": ModelPrompt(system_prompt=fallback["system_prompt"].strip()),
    }
