"""验收动作证据身份的构造与字段级失效判断。

本模块把候选提交身份和动作相关身份分开：前者说明证据在哪个候选上产生，后者只
包含该动作真正依赖的源码、冻结输入、运行参数和外部版本。这样，普通进度文档变化
不会迫使无关业务重跑，而规格、数据分母、模型、设备等相关字段变化一定使证据失效。
所有摘要均基于原始字节或规范化 JSON，动态服务是否在线由本轮 preflight 负责。
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import subprocess
from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from tests.acceptance.models import (
    ActionPolicy,
    EvidenceIdentity,
    EvidenceStatus,
    IdentityComparison,
    ManifestError,
    RuntimeContext,
)


# 这些字段依赖真实运行环境或外部制品，清单不能用一个空值冒充已冻结身份。
_RUNTIME_IDENTITY_FIELDS = frozenset(
    {
        "model",
        "prompt",
        "thresholds",
        "database_schema",
        "dependencies",
        "build_tools",
        "apk",
        "device",
        "ui_scripts",
        "performance_conditions",
    }
)
_FROZEN_INPUT_ROLES = frozenset({"specifications", "plans", "contracts", "datasets"})


def freeze_component(value: Any) -> Any:
    """把身份字段递归转换为稳定、只读且可比较的值。

    参数：任意由字符串、数值、布尔值、路径、枚举、映射或序列组成的身份值。
    返回：键排序后的 ``MappingProxyType``、元组或标量。
    异常：无法稳定序列化的对象会触发 ``ManifestError``，避免用对象地址生成摘要。
    """
    if isinstance(value, Enum):
        return freeze_component(value.value)
    if isinstance(value, Path):
        return value.as_posix()
    if is_dataclass(value) and not isinstance(value, type):
        return freeze_component(asdict(value))
    if isinstance(value, Mapping):
        # 键先转成字符串并排序，使 YAML、普通 dict 和 MappingProxyType 得到同一身份。
        normalized = {str(key): item for key, item in value.items()}
        return MappingProxyType(
            {key: freeze_component(normalized[key]) for key in sorted(normalized)}
        )
    if isinstance(value, (list, tuple)):
        return tuple(freeze_component(item) for item in value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ManifestError(f"身份字段包含无法规范化的类型: {type(value).__name__}")


def _plain_component(value: Any) -> Any:
    """把只读身份恢复为 JSON 可编码结构，不改变键顺序或标量含义。"""
    if isinstance(value, Mapping):
        return {str(key): _plain_component(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain_component(item) for item in value]
    return value


def canonical_sha256(value: Any) -> str:
    """计算规范化 JSON 的 SHA256；不受字典插入顺序和本机 ASCII 设置影响。"""
    frozen = freeze_component(value)
    payload = json.dumps(
        _plain_component(frozen),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _safe_relative_path(root: Path, raw_path: str) -> tuple[Path, str]:
    """解析仓库相对路径并拒绝越界，返回绝对路径和统一斜杠形式。"""
    candidate = (root / raw_path).resolve()
    try:
        relative = candidate.relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise ManifestError(f"身份文件越出仓库根: {raw_path}") from exc
    return candidate, relative


def _sha256_file(path: Path) -> str:
    """按原始字节计算文件摘要，编码和换行差异都会使身份失效。"""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ManifestError(f"无法读取身份文件: {path}") from exc


def _git_blob(root: Path, path: Path) -> str:
    """调用 Git 计算工作树文件 blob，证明摘要对应真实 Git 对象算法。"""
    completed = subprocess.run(
        ["git", "hash-object", "--", str(path)],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        shell=False,
    )
    blob = completed.stdout.strip()
    if completed.returncode != 0 or len(blob) != 40:
        raise ManifestError(f"无法计算 Git blob: {path.relative_to(root).as_posix()}")
    return blob


def _iter_tracked_paths(root: Path) -> tuple[str, ...]:
    """读取 Git 已跟踪路径；全量动作以此建立保守源码身份。"""
    completed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        capture_output=True,
        check=False,
        shell=False,
    )
    if completed.returncode != 0:
        raise ManifestError(f"无法读取 Git 跟踪文件: {root}")
    return tuple(
        sorted(
            item.decode("utf-8", errors="strict").replace("\\", "/")
            for item in completed.stdout.split(b"\0")
            if item
        )
    )


def _expand_path(root: Path, raw_path: str) -> tuple[str, ...]:
    """把动作参数中的单文件或目录展开为稳定文件列表。"""
    path, relative = _safe_relative_path(root, raw_path)
    if path.is_file():
        return (relative,)
    if path.is_dir():
        # 目录动作只纳入 Git 跟踪源文件；运行产生的 __pycache__、JUnit 或临时产物
        # 不属于候选源码，若纳入会导致动作自己执行后立刻使证据身份失效。
        prefix = relative.rstrip("/") + "/"
        return tuple(item for item in _iter_tracked_paths(root) if item.startswith(prefix))
    # 已审核动作引用缺失文件通常说明仓库结构变化，必须在身份阶段明确阻塞。
    raise ManifestError(f"动作相关路径不存在: {relative}")


def _category_paths(action: ActionPolicy, context: RuntimeContext, root: Path) -> tuple[str, ...]:
    """从分类规则展开直接关联此动作的已跟踪文件。"""
    tracked = _iter_tracked_paths(root)
    patterns: list[str] = []
    for category in context.policy.categories.values():
        if action.action_id in category.actions:
            patterns.extend(category.patterns)
    return tuple(
        path
        for path in tracked
        if any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)
    )


def _derived_relevant_paths(
    action: ActionPolicy,
    context: RuntimeContext,
    root: Path,
) -> tuple[str, ...]:
    """在没有任务专用覆盖时，从受信策略推导动作相关文件。"""
    configured = context.adapters.get("relevant_paths", {})
    if isinstance(configured, Mapping) and action.action_id in configured:
        return tuple(dict.fromkeys(str(item) for item in configured[action.action_id]))

    # 全量回归必须覆盖所有已跟踪输入；其余动作优先使用精确测试/脚本路径和分类映射。
    if "full_regression" in action.risk_tags:
        return _iter_tracked_paths(root)

    candidates: list[str] = []
    test_paths = action.parameters.get("test_paths", ())
    if isinstance(test_paths, (tuple, list)):
        for path in test_paths:
            candidates.extend(_expand_path(root, str(path)))

    module = action.parameters.get("module")
    if isinstance(module, str) and module:
        module_path = module.replace(".", "/") + ".py"
        absolute, relative = _safe_relative_path(root, module_path)
        if absolute.is_file():
            candidates.append(relative)

    flow = action.parameters.get("flow")
    if isinstance(flow, str) and flow:
        workdir = str(action.parameters.get("workdir", ""))
        candidates.extend(_expand_path(root, str(Path(workdir) / flow)))

    candidates.extend(_category_paths(action, context, root))
    return tuple(sorted(dict.fromkeys(candidates)))


def _file_components(root: Path, paths: Sequence[str]) -> Mapping[str, Any]:
    """为每个动作相关文件同时记录原始字节 SHA256 与工作树 Git blob。"""
    result: dict[str, Any] = {}
    for raw_path in sorted(dict.fromkeys(paths)):
        path, relative = _safe_relative_path(root, raw_path)
        if not path.is_file():
            raise ManifestError(f"身份文件不存在: {relative}")
        result[relative] = {
            "sha256": _sha256_file(path),
            "git_blob": _git_blob(root, path),
        }
    return freeze_component(result)


def _frozen_role_component(context: RuntimeContext, role: str) -> Mapping[str, Any]:
    """从清单中的已验证冻结元数据构造规格、计划、契约或数据集身份。"""
    values: dict[str, Any] = {}
    for item in context.manifest.frozen_inputs.get(role, ()):
        path = str(item.path).replace("\\", "/")
        entry: dict[str, Any] = {"sha256": str(item.sha256)}
        if getattr(item, "denominator", None) is not None:
            entry["denominator"] = int(item.denominator)
        values[path] = entry
    return freeze_component(values)


def _runtime_identity_value(context: RuntimeContext, field: str) -> Any:
    """读取必需运行身份；拒绝缺失或空值，防止错误证据被长期复用。"""
    configured = context.adapters.get("identity_values", {})
    if not isinstance(configured, Mapping) or field not in configured:
        raise ManifestError(f"动作身份缺少必需运行字段: {field}")
    value = configured[field]
    if value is None or value == "" or value == () or value == {}:
        raise ManifestError(f"动作身份的运行字段为空: {field}")
    return freeze_component(value)


def build_evidence_identity(action: ActionPolicy, context: RuntimeContext) -> EvidenceIdentity:
    """按动作 ``identity_inputs`` 构造可审计证据身份。

    参数：受信动作和已解析运行上下文。
    返回：同时保存候选 ID、动作身份摘要和明细字段的 ``EvidenceIdentity``。
    异常：仓库、文件或必需运行身份缺失时抛出 ``ManifestError``。
    """
    if action.repository not in context.repository_roots:
        raise ManifestError(f"动作仓库根未解析: {action.repository}")
    root = context.repository_roots[action.repository].resolve()
    relevant_paths: tuple[str, ...] | None = None
    components: dict[str, Any] = {}

    for field in action.identity_inputs:
        if field in _FROZEN_INPUT_ROLES:
            components[field] = _frozen_role_component(context, field)
            continue

        if field in {"sources", "test_drivers"}:
            if relevant_paths is None:
                relevant_paths = _derived_relevant_paths(action, context, root)
            components[field] = _file_components(root, relevant_paths)
            continue

        if field == "action_registry":
            # 注册表本身和命令构造器决定可执行 argv，任一字节变化都应使组合证据失效。
            policy_path = root / "config" / "acceptance" / "verification-policy.yaml"
            actions_path = root / "tests" / "acceptance" / "actions.py"
            registry_paths = (
                policy_path.relative_to(root).as_posix(),
                actions_path.relative_to(root).as_posix(),
            )
            components[field] = _file_components(root, registry_paths)
            continue

        if field == "build_parameters":
            components[field] = freeze_component(action.parameters)
            continue

        if field in _RUNTIME_IDENTITY_FIELDS:
            components[field] = _runtime_identity_value(context, field)
            continue

        raise ManifestError(f"动作 {action.action_id} 声明未知身份字段: {field}")

    frozen = freeze_component(components)
    # 摘要包含 action_id，避免两个动作恰好拥有相同输入时互相复用证据。
    action_identity_id = canonical_sha256(
        {"action_id": action.action_id, "components": frozen}
    )
    return EvidenceIdentity(
        action_id=action.action_id,
        candidate_id=context.candidate_id,
        action_identity_id=action_identity_id,
        components=frozen,
    )


def _changed_fields(previous: Any, current: Any, prefix: str = "") -> tuple[str, ...]:
    """递归比较身份字段，返回稳定排序的叶子路径。"""
    if isinstance(previous, Mapping) and isinstance(current, Mapping):
        changed: list[str] = []
        for key in sorted(set(previous) | set(current), key=str):
            child = f"{prefix}.{key}" if prefix else str(key)
            if key not in previous or key not in current:
                changed.append(child)
                continue
            changed.extend(_changed_fields(previous[key], current[key], child))
        return tuple(changed)

    if isinstance(previous, tuple) and isinstance(current, tuple):
        changed = []
        maximum = max(len(previous), len(current))
        for index in range(maximum):
            child = f"{prefix}.{index}" if prefix else str(index)
            if index >= len(previous) or index >= len(current):
                changed.append(child)
                continue
            changed.extend(_changed_fields(previous[index], current[index], child))
        return tuple(changed)

    return () if previous == current else (prefix or "<root>",)


def compare_identity(
    previous: EvidenceIdentity,
    current: EvidenceIdentity,
) -> IdentityComparison:
    """比较两份动作身份并给出 exact、unaffected 或字段级拒绝结论。"""
    if previous.action_id != current.action_id:
        return IdentityComparison(False, None, ("action_id",))

    changed = tuple(sorted(_changed_fields(previous.components, current.components)))
    # 不能只相信调用方传入的 action_identity_id；明细相同后再核对规范化摘要。
    expected_previous = canonical_sha256(
        {"action_id": previous.action_id, "components": previous.components}
    )
    expected_current = canonical_sha256(
        {"action_id": current.action_id, "components": current.components}
    )
    if changed or expected_previous != expected_current:
        return IdentityComparison(False, None, changed or ("action_identity_id",))

    status = (
        EvidenceStatus.REUSED_EXACT
        if previous.candidate_id == current.candidate_id
        else EvidenceStatus.REUSED_UNAFFECTED
    )
    return IdentityComparison(True, status, ())
