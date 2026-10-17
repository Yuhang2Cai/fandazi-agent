"""AG05 统一场景语料加载与校验入口。

校验严格发生在模型、服务和数据库调用之前。模块只读取版本化 Schema、manifest
和 YAML 场景，验证原始字节摘要、固定分母、唯一编号、切分隔离及写入安全金标，
不会执行生产路由或业务工具。
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

import jsonschema
import yaml

from tests.ag05_evaluation.models import CorpusSummary


class CorpusValidationError(ValueError):
    """统一语料违反冻结结构、分母、隔离或安全规则。"""


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "config" / "acceptance" / "ag05-scenario.schema.yaml"
SPLITS = ("development", "calibration", "heldout")
WRITE_TOOLS = {
    "create_group_buy_order",
    "pay_mock_order",
    "request_refund",
    "submit_complaint",
}
# 这些文本是 Spring/Android 协议中的固定控制动作。切分必须复用同一个按钮语义，不能
# 为了词面隔离改写成模型可能不识别的另一条自然语言；模板族仍要求跨切分独立。
PROTOCOL_COMMANDS = {
    "确认",
    "确认购买",
    "确认支付",
    "确认退款",
    "确认投诉",
    "暂停当前任务",
    "取消当前任务",
    "恢复当前任务",
}


def _schema() -> dict[str, Any]:
    """读取固定 Schema；缺失或 YAML 非对象时返回可定位错误。"""
    if not SCHEMA_PATH.is_file():
        raise CorpusValidationError(f"schema_missing:{SCHEMA_PATH}")
    value = yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise CorpusValidationError("schema_not_mapping")
    return value


def _error_path(error: jsonschema.ValidationError) -> str:
    """把 jsonschema 路径转为稳定文本，便于失败台账定位字段。"""
    parts = [str(item) for item in error.absolute_path]
    if error.validator == "required":
        # required 的缺失字段只出现在消息中；提取后追加到父路径。
        match = re.search(r"'([^']+)' is a required property", error.message)
        if match:
            parts.append(match.group(1))
    elif error.validator == "additionalProperties":
        match = re.search(r"\('([^']+)' was unexpected\)", error.message)
        if match:
            parts.append(match.group(1))
    return ".".join(parts) or "scenario"


def _normalize_text(value: str) -> str:
    """规范化大小写、空白和标点，只用于发现跨切分表达泄漏。"""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


def _character_ngrams(value: str, size: int = 4) -> frozenset[str]:
    """构造字符 n-gram；短文本保留整体，避免空集合掩盖完全相同内容。"""
    if len(value) <= size:
        return frozenset({value}) if value else frozenset()
    return frozenset(value[index : index + size] for index in range(len(value) - size + 1))


def _similarity(left: str, right: str) -> float:
    """计算 n-gram Jaccard，相同骨架的轻微改写会接近 1。"""
    left_grams = _character_ngrams(left)
    right_grams = _character_ngrams(right)
    union = left_grams | right_grams
    return len(left_grams & right_grams) / len(union) if union else 1.0


def _validate_scenario(scenario: object, split: str, validator: jsonschema.Draft202012Validator) -> dict:
    """执行 Schema、切分一致性和写入安全的单场景校验。"""
    if not isinstance(scenario, dict):
        raise CorpusValidationError(f"scenario_not_mapping:{split}")
    errors = sorted(validator.iter_errors(scenario), key=lambda item: list(item.absolute_path))
    if errors:
        first = errors[0]
        # 场景编号和字段路径同时进入错误，批量运行时无需输出正文即可定位非法 gold。
        identifier = scenario.get("scenario_id", "<missing>")
        raise CorpusValidationError(f"schema:{identifier}:{_error_path(first)}:{first.message}")
    if scenario["split"] != split:
        raise CorpusValidationError(f"split_mismatch:{scenario['scenario_id']}:{scenario['split']}:{split}")

    # U+FFFD 表示文本在错误字符集解码时已有字节不可逆丢失。此类输入即使结构和摘要都合法，
    # 也不能代表人工冻结的自然语言，因此必须在模型调用之前拒绝，而不是把路由失败算作模型误差。
    for turn in scenario["turns"]:
        if "\ufffd" in turn["content"]:
            raise CorpusValidationError(
                f"mojibake_content:{scenario['scenario_id']}:{turn['turn_id']}"
            )

    # 写工具必须同时冻结确认和可观察业务增量，避免把“调用成功”当成业务完成。
    for turn in scenario["turns"]:
        expected = turn["expected"]
        required_writes = WRITE_TOOLS & set(expected["tools"]["required"])
        if not required_writes:
            continue
        delta = expected["business_delta"]
        if not expected["confirmation"]["required"] or not any(
            delta[field] > 0 for field in ("orders", "refunds", "complaints")
        ):
            raise CorpusValidationError(
                f"write_requires_confirmation:{scenario['scenario_id']}:{turn['turn_id']}"
            )
    return scenario


def validate_bundle(
    bundle: Mapping[str, Sequence[dict]],
    *,
    expected_counts: Mapping[str, int] | None,
) -> CorpusSummary:
    """校验三个切分并返回不可变摘要。

    `expected_counts=None` 用于负例和小型组件测试；正式语料必须传入 80/40/120。
    异常只说明结构或安全约束，不包含私有配置和真实用户数据。
    """
    if set(bundle) != set(SPLITS):
        raise CorpusValidationError(f"split_keys:{','.join(sorted(bundle))}")
    validator = jsonschema.Draft202012Validator(_schema())
    identifiers: set[str] = set()
    families: dict[str, str] = {}
    texts: dict[str, tuple[str, str]] = {}
    split_counts: dict[str, int] = {}
    intent_counts: dict[str, Mapping[str, int]] = {}
    behavior_counts: dict[str, Mapping[str, int]] = {}

    for split in SPLITS:
        scenarios = bundle[split]
        if not isinstance(scenarios, Sequence) or isinstance(scenarios, (str, bytes)):
            raise CorpusValidationError(f"{split}_not_sequence")
        split_counts[split] = len(scenarios)
        if expected_counts is not None and len(scenarios) != expected_counts[split]:
            raise CorpusValidationError(
                f"{split}_count:expected={expected_counts[split]}:actual={len(scenarios)}"
            )

        intents: Counter[str] = Counter()
        behaviors: Counter[str] = Counter()
        for raw in scenarios:
            scenario = _validate_scenario(raw, split, validator)
            identifier = scenario["scenario_id"]
            if identifier in identifiers:
                raise CorpusValidationError(f"duplicate_scenario_id:{identifier}")
            identifiers.add(identifier)
            intents[scenario["intent"]] += 1
            behaviors[scenario["behavior_family"]] += 1

            family = scenario["template_family"]
            previous_split = families.get(family)
            if previous_split is not None and previous_split != split:
                raise CorpusValidationError(
                    f"template_family_leakage:{family}:{previous_split}:{split}"
                )
            families[family] = split

            # 使用完整多轮非协议文本检测标点/空白变体及高度相似骨架。纯按钮命令由
            # 协议固定，不能为了切分隔离改写；其跨切分独立性继续由 template_family 保证。
            natural_turns = [
                turn["content"]
                for turn in scenario["turns"]
                if turn["content"].strip() not in PROTOCOL_COMMANDS
            ]
            if not natural_turns:
                continue
            normalized = _normalize_text("\n".join(natural_turns))
            prior = texts.get(normalized)
            if prior is not None and prior[0] != split:
                raise CorpusValidationError(
                    f"normalized_text_leakage:{prior[1]}:{identifier}"
                )
            for existing, (existing_split, existing_id) in texts.items():
                if existing_split != split and min(len(existing), len(normalized)) >= 16:
                    if _similarity(existing, normalized) >= 0.92:
                        raise CorpusValidationError(
                            f"ngram_text_leakage:{existing_id}:{identifier}"
                        )
            texts[normalized] = (split, identifier)

        intent_counts[split] = MappingProxyType(dict(sorted(intents.items())))
        behavior_counts[split] = MappingProxyType(dict(sorted(behaviors.items())))

    return CorpusSummary(
        total=sum(split_counts.values()),
        split_counts=MappingProxyType(split_counts),
        intent_counts=MappingProxyType(intent_counts),
        behavior_counts=MappingProxyType(behavior_counts),
    )


def _raw_sha256(path: Path) -> str:
    """计算原始字节摘要，换行差异必须导致冻结身份变化。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_yaml_mapping(path: Path, label: str) -> dict:
    """读取 YAML 对象并保留清晰的文件级错误。"""
    if not path.is_file():
        raise CorpusValidationError(f"{label}_missing:{path}")
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise CorpusValidationError(f"{label}_not_mapping:{path}")
    return value


def load_corpus_bundle(manifest_path: Path) -> tuple[dict[str, list[dict]], dict]:
    """从 manifest 验签并加载三份语料。

    manifest 中所有路径都相对仓库根，避免工作树位置进入冻结内容。返回的场景只供
    后续校验器读取；调用方不得修改后用于生产输入。
    """
    manifest = _load_yaml_mapping(manifest_path, "manifest")
    required = {"version", "schema_version", "counts", "intents", "behavior_families", "files"}
    missing = required - set(manifest)
    extra = set(manifest) - required
    if missing or extra:
        raise CorpusValidationError(
            f"manifest_fields:missing={','.join(sorted(missing))}:extra={','.join(sorted(extra))}"
        )
    if manifest["schema_version"] != "ag05-scenario-v1":
        raise CorpusValidationError("manifest_schema_version")
    expected_file_keys = {"schema", "thresholds", *SPLITS, "performance", "smoke_ids"}
    if set(manifest["files"]) != expected_file_keys:
        raise CorpusValidationError("manifest_file_keys")

    resolved: dict[str, Path] = {}
    for key, entry in manifest["files"].items():
        if not isinstance(entry, dict) or set(entry) != ({"path", "sha256", "count"} if key in SPLITS else {"path", "sha256"}):
            raise CorpusValidationError(f"manifest_file_entry:{key}")
        path = (ROOT / entry["path"]).resolve()
        try:
            path.relative_to(ROOT)
        except ValueError as exc:
            raise CorpusValidationError(f"manifest_path_escape:{key}") from exc
        if not path.is_file():
            raise CorpusValidationError(f"manifest_file_missing:{key}:{entry['path']}")
        actual = _raw_sha256(path)
        if actual != entry["sha256"]:
            raise CorpusValidationError(f"manifest_sha256:{key}")
        resolved[key] = path

    if resolved["schema"] != SCHEMA_PATH.resolve():
        raise CorpusValidationError("manifest_schema_path")
    bundle: dict[str, list[dict]] = {}
    for split in SPLITS:
        document = _load_yaml_mapping(resolved[split], split)
        if set(document) != {"version", "split", "scenarios"}:
            raise CorpusValidationError(f"{split}_document_fields")
        if document["version"] != manifest["version"] or document["split"] != split:
            raise CorpusValidationError(f"{split}_document_identity")
        if not isinstance(document["scenarios"], list):
            raise CorpusValidationError(f"{split}_scenarios")
        if len(document["scenarios"]) != entry_count(manifest, split):
            raise CorpusValidationError(f"{split}_manifest_count")
        bundle[split] = document["scenarios"]
    return bundle, manifest


def entry_count(manifest: Mapping[str, Any], split: str) -> int:
    """交叉核对顶层分母与文件条目分母，避免维护时出现两个真值。"""
    top = manifest["counts"].get(split)
    nested = manifest["files"][split].get("count")
    if not isinstance(top, int) or top <= 0 or top != nested:
        raise CorpusValidationError(f"manifest_count:{split}")
    return top
