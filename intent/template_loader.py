"""加载团购 十三类意图配置，作为两个分类模型与阈值策略的唯一模板来源。

依赖 PyYAML 和共享 INTENT_NAMES；加载时检查标签完整性、正反边界例及提示词。
旧外卖标签属于非法配置，不自动改名，也不拼接历史模板到当前模型输入。
"""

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
    """读取 path 指向的 UTF-8 YAML，返回完整 IntentTemplate，不修改源文件。

    结构、标签或样例不足时抛出 ValueError；文件和 YAML 读取错误由调用方处理。
    """
    # 输入校验：先确认对象结构，避免错误配置被部分加载为可运行目录。
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("模板根节点必须是对象")

    # 数据规范化与规则判断：集中校验版本、阈值、全部标签和模型提示词。
    version = _required_text(raw, "version")
    thresholds = _load_thresholds(raw.get("thresholds"))
    intents = _load_intents(raw.get("intents"))
    models = _load_models(raw.get("models"))
    # 结果构造：只有完整校验通过才发布共享模板，防止不同模型看到残缺定义。
    return IntentTemplate(version, thresholds, intents, models)


def _required_text(data: dict[str, Any], key: str) -> str:
    """提取非空文本并去除展示空白；缺失时抛出含字段名的 ValueError。"""
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"模板缺少有效的 {key}")
    return value.strip()


def _load_thresholds(raw: Any) -> Thresholds:
    """校验阈值对象并构造策略输入，不改变默认 0.80 与 0.10 的配置。"""
    if not isinstance(raw, dict):
        raise ValueError("模板缺少 thresholds")
    confidence = _threshold_value(raw, "confidence")
    margin = _threshold_value(raw, "margin")
    return Thresholds(confidence=confidence, margin=margin)


def _threshold_value(data: dict[str, Any], key: str) -> float:
    """将合法概率阈值转换为浮点数，越界或类型错误时拒绝启动。"""
    value = data.get(key)
    if not isinstance(value, (int, float)) or not 0 <= float(value) <= 1:
        raise ValueError(f"threshold {key} 必须在 0 到 1 之间")
    return float(value)


def _load_intents(raw: Any) -> tuple[IntentDefinition, ...]:
    """完整校验团购标签与样例，返回定义元组；重复、缺失或旧标签都拒绝。"""
    if not isinstance(raw, list):
        raise ValueError("intents 必须是列表")

    definitions: list[IntentDefinition] = []
    names: list[str] = []
    # 第一轮检查标签集合；先发现冲突或旧标签，再读取较大的样例内容。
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
        raise ValueError("intents 必须完整覆盖十三个意图")
    if len(names) != len(INTENT_NAMES):
        raise ValueError(f"intents 必须包含 {len(INTENT_NAMES)} 个意图")

    # 第二轮将正反例及边界例规范化后构造定义，两个分类模型共用同一语义来源。
    for item in raw:
        name = item["name"]
        description = _required_text(item, "description")
        positive = _examples(item, "positive_examples", minimum=6)
        negative = _examples(item, "negative_examples", minimum=3)
        boundary = _examples(item, "boundary_examples", minimum=2)
        definitions.append(IntentDefinition(name, description, positive, negative, boundary))
    return tuple(definitions)


def _examples(data: dict[str, Any], key: str, minimum: int) -> tuple[str, ...]:
    """读取至少 minimum 条非空示例，保留用户语义而只修剪两端空白。"""
    values = data.get(key)
    if (
        not isinstance(values, list)
        or len(values) < minimum
        or not all(isinstance(x, str) and x.strip() for x in values)
    ):
        raise ValueError(f"意图的 {key} 至少需要 {minimum} 条有效样例")
    return tuple(value.strip() for value in values)


def _load_models(raw: Any) -> dict[str, ModelPrompt]:
    """校验快模型与重型提示词字段并返回模型配置；不读取或保存任何密钥。"""
    if not isinstance(raw, dict):
        raise ValueError("模板缺少 models")
    decision = raw.get("decision")
    fallback = raw.get("fallback")
    if not isinstance(decision, dict) or not isinstance(decision.get("instructions"), str):
        raise ValueError("decision 模型缺少 instructions")
    if not isinstance(fallback, dict) or not isinstance(fallback.get("system_prompt"), str):
        raise ValueError("fallback 模型缺少 system_prompt")
    # 这是接受策略而非新意图或模型问题；缺省兼容历史模板，显式非法配置必须拒绝启动。
    guarded = decision.get("require_fallback_intents", [])
    if not isinstance(guarded, list) or any(not isinstance(item,str) or item not in INTENT_NAMES for item in guarded) or len(set(guarded)) != len(guarded):
        raise ValueError("decision 的 require_fallback_intents 必须是无重复的合法标签列表")
    # 输出说明缺省表示旧模板；显式提供却为空或类型错误时必须拒绝，不能静默降级。
    output_instructions = None
    if "output_instructions" in fallback:
        value = fallback["output_instructions"]
        if not isinstance(value, str) or not value.strip():
            raise ValueError("fallback 的 output_instructions 必须为非空文本")
        output_instructions = value.strip()
    # 最终复核是业务提示的一部分；旧模板可以省略，现行模板一旦声明就必须是非空文本。
    boundary_checklist = None
    if "boundary_checklist" in fallback:
        value = fallback["boundary_checklist"]
        if not isinstance(value, str) or not value.strip():
            raise ValueError("fallback 的 boundary_checklist 必须为非空文本")
        boundary_checklist = value.strip()
    return {
        "decision": ModelPrompt(instructions=decision["instructions"].strip(), require_fallback_intents=tuple(guarded)),
        "fallback": ModelPrompt(
            system_prompt=fallback["system_prompt"].strip(),
            boundary_checklist=boundary_checklist,
            output_instructions=output_instructions,
        ),
    }
