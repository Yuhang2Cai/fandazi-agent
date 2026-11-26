"""加载并校验第一层人工审核的整句意图规则。

本模块把 YAML 文案转换为规范化文本到意图的只读哈希索引。加载阶段集中发现
配置错误，运行阶段只需要一次字典查询，从而避免请求处理中出现子串或模糊匹配。
"""

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Collection, Mapping, cast

import yaml

from intent.local_text_cleaner import normalize_for_exact_match
from intent.models import IntentName


# v3 扩充团购固定整句；规范化与冲突检查不变，旧版本保留用于离线复核历史结果。
# 旧餐饮版本仍可解析，但当前分类器只允许团购标签，无法激活整份旧规则。
_SUPPORTED_RULE_VERSIONS = frozenset({
    "local-exact-v1", "group-buying-local-exact-v1", "group-buying-local-exact-v2",
    "group-buying-local-exact-v3",
})
_SUPPORTED_NORMALIZATION_VERSION = "local-exact-normalization-v1"
_EXPECTED_TOP_LEVEL_KEYS = frozenset({"version", "normalization", "intents"})
_EXPECTED_NORMALIZATION_KEYS = frozenset(
    {
        "version",
        "unicode",
        "lowercase_ascii",
        "trim_whitespace",
        "trim_terminal_punctuation",
        "collapse_repeated_punctuation",
        "remove_line_breaks",
        "remove_emoji",
        "strip_html_tags",
        "remove_invalid_urls",
        "remove_redundant_decorations",
    }
)


@dataclass(frozen=True)
class LocalExactTemplate:
    """保存本地规则版本和不可变的规范化整句索引。"""

    version: str
    normalization_version: str
    index: Mapping[str, IntentName]


def _required_text(value: Any, field_name: str) -> str:
    """读取非空文本字段，并用统一异常信息报告配置错误。"""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} 必须是非空文本")
    return value.strip()


def _validate_normalization(raw: Any) -> str:
    """校验 YAML 声明的清洗行为与当前实现支持的固定版本一致。"""
    if not isinstance(raw, dict):
        raise ValueError("normalization 必须是对象")
    unexpected = set(raw) - _EXPECTED_NORMALIZATION_KEYS
    missing = _EXPECTED_NORMALIZATION_KEYS - set(raw)
    if unexpected:
        raise ValueError(f"normalization 存在非法字段：{sorted(unexpected)}")
    if missing:
        raise ValueError(f"normalization 缺少字段：{sorted(missing)}")

    version = _required_text(raw.get("version"), "normalization.version")
    if version != _SUPPORTED_NORMALIZATION_VERSION:
        raise ValueError(f"不支持的 normalization 版本：{version}")
    if raw.get("unicode") != "NFKC":
        raise ValueError("normalization.unicode 必须是 NFKC")

    # 这些开关描述当前清洗器的固定能力，必须全部开启，避免配置看似生效但代码行为不同。
    boolean_fields = _EXPECTED_NORMALIZATION_KEYS - {"version", "unicode"}
    if any(raw.get(field) is not True for field in boolean_fields):
        raise ValueError("normalization 的清洗开关必须全部为 true")
    return version


def _validate_top_level(raw: Any) -> tuple[str, str, dict[str, Any]]:
    """校验根节点类型、字段集合和两个版本字段。"""
    if not isinstance(raw, dict):
        raise ValueError("本地规则根节点必须是对象")
    unexpected = set(raw) - _EXPECTED_TOP_LEVEL_KEYS
    if unexpected:
        raise ValueError(f"本地规则存在非法字段：{sorted(unexpected)}")
    missing = _EXPECTED_TOP_LEVEL_KEYS - set(raw)
    if missing:
        raise ValueError(f"本地规则缺少字段：{sorted(missing)}")

    version = _required_text(raw.get("version"), "version")
    if version not in _SUPPORTED_RULE_VERSIONS:
        raise ValueError(f"不支持的本地规则版本：{version}")
    normalization_version = _validate_normalization(raw.get("normalization"))
    intents = raw.get("intents")
    if not isinstance(intents, dict) or not intents:
        raise ValueError("intents 必须是非空对象")
    return version, normalization_version, intents


def _validate_intent_name(name: Any, allowed_intents: set[str]) -> str:
    """确认规则意图属于调用方白名单，并禁止第一层终结范围外意图。"""
    intent_name = _required_text(name, "意图名称")
    if intent_name == "out_of_scope":
        raise ValueError("out_of_scope 不允许配置本地规则")
    if intent_name not in allowed_intents:
        raise ValueError(f"未知意图：{intent_name}")
    return intent_name


def _add_rule(
    index: dict[str, IntentName],
    raw_phrase: Any,
    intent_name: str,
) -> None:
    """清洗并加入单条文案，同时检查同意图重复和跨意图冲突。"""
    # 空字符串无法表达任何可审核意图，单独给出明确错误，便于定位配置问题。
    if not isinstance(raw_phrase, str) or not raw_phrase.strip():
        raise ValueError(f"空文案：{intent_name}")
    phrase = _required_text(raw_phrase, f"{intent_name} 文案")
    result = normalize_for_exact_match(phrase)
    if result.lossy_cleanup:
        raise ValueError(
            f"规则文案有损，不能进入第一层：{phrase}；事件={result.cleaning_events}"
        )
    if not result.normalized_query:
        raise ValueError(f"规则文案为空：{phrase}")

    existing_intent = index.get(result.normalized_query)
    if existing_intent is not None:
        if existing_intent == intent_name:
            raise ValueError(f"规则文案重复：{phrase}")
        raise ValueError(
            f"规则规范化冲突：{phrase} 已属于 {existing_intent}，不能归入 {intent_name}"
        )
    index[result.normalized_query] = cast(IntentName, intent_name)


def _build_index(raw_intents: dict[str, Any], allowed_intents: set[str]) -> dict[str, IntentName]:
    """遍历全部配置并构建索引；任何异常都会在返回前抛出。"""
    index: dict[str, IntentName] = {}
    for raw_name, raw_phrases in raw_intents.items():
        intent_name = _validate_intent_name(raw_name, allowed_intents)
        if not isinstance(raw_phrases, list) or not raw_phrases:
            raise ValueError(f"{intent_name} 的文案必须是非空列表")
        for raw_phrase in raw_phrases:
            _add_rule(index, raw_phrase, intent_name)
    return index


def load_local_exact_template(
    path: Path,
    allowed_intents: Collection[str],
) -> LocalExactTemplate:
    """严格读取 YAML 并返回不可变的规范化整句哈希索引。

    参数:
        path: 本地规则 YAML 文件路径。
        allowed_intents: 当前项目允许的意图白名单。

    返回:
        通过完整校验的 ``LocalExactTemplate``。

    异常:
        ``ValueError`` 表示配置结构、版本、规则内容或冲突校验失败。
    """
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"无法读取本地规则文件：{path}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"本地规则 YAML 解析失败：{path}") from exc

    version, normalization_version, raw_intents = _validate_top_level(raw)
    allowed_set = set(allowed_intents)
    index = _build_index(raw_intents, allowed_set)

    # 只有全部规则验证成功后才创建只读视图，避免调用方拿到半成品索引。
    return LocalExactTemplate(
        version=version,
        normalization_version=normalization_version,
        index=MappingProxyType(index),
    )
