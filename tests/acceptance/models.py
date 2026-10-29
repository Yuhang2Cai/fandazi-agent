"""验收流程 v2 的领域类型、策略加载与任务清单校验。

本模块位于验收驱动目录中，只描述门控自身的数据边界。加载顺序固定为：
读取 UTF-8 文档、执行 JSON Schema 校验、规范化不可变类型、核对跨字段关系，
最后验证冻结文件的候选检出字节摘要。为消除既有工作树残留旧行尾造成的假漂移，
加载器会执行只读 Git 查询；模块不运行验收动作，也不读取密钥值。
"""

from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

import jsonschema
import yaml


# 只有这组已经完成独立验收并进入 master 的提交可以成为历史冻结输入的后继。
# 固定在代码中可避免仅篡改登记 YAML 就放宽验收边界。
_AUTHORIZED_FROZEN_SUCCESSOR_COMMITS = frozenset({
    "12dbb6b990fd74cfacc51dfa4889ee85ab07e33f",
})
_FROZEN_SUCCESSOR_REGISTRY = Path("config/acceptance/authorized-frozen-successors.yaml")


class ManifestError(ValueError):
    """表示策略或任务清单在执行前无法建立可信边界。"""


class ExecutionError(RuntimeError):
    """表示已注册动作无法安全构造、执行或验证结果。"""


class FinalizationError(RuntimeError):
    """表示必需证据尚未闭合，不能生成通过结论。"""


class Stage(str, Enum):
    """可执行验收阶段；枚举顺序与策略中的 V0—V8 一致。"""

    V0 = "V0"
    V1 = "V1"
    V2 = "V2"
    V3 = "V3"
    V4 = "V4"
    V5 = "V5"
    V6 = "V6"
    V7 = "V7"
    V8 = "V8"


class EvidenceStatus(str, Enum):
    """证据索引允许的状态，避免调用方用任意字符串伪装通过。"""

    NEW_RUN = "new_run"
    REUSED_EXACT = "reused_exact"
    REUSED_UNAFFECTED = "reused_unaffected"
    PENDING = "pending"
    BLOCKED = "blocked"
    FAILED = "failed"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True)
class RepositorySpec:
    """任务涉及的仓库身份；绝对路径只通过 root_env 在本机解析。"""

    name: str
    root_env: str
    base_commit: str


@dataclass(frozen=True)
class FrozenInput:
    """一项冻结文档或数据集；数据集还必须保留固定分母。"""

    role: str
    path: str
    sha256: str
    denominator: int | None = None


@dataclass(frozen=True)
class ActionPolicy:
    """一个受信动作的完整元数据，不包含任务清单提供的命令文本。"""

    action_id: str
    stage: Stage
    repository: str
    handler: str
    depends_on: tuple[str, ...]
    resources: tuple[str, ...]
    preflight: tuple[str, ...]
    risk_tags: tuple[str, ...]
    identity_inputs: tuple[str, ...]
    parallel_safe: bool
    timeout_seconds: int
    parameters: Mapping[str, Any]
    required_artifacts: tuple[str, ...]


@dataclass(frozen=True)
class CategoryPolicy:
    """路径类别及其必须扩大的动作集合。"""

    name: str
    patterns: tuple[str, ...]
    actions: tuple[str, ...]


@dataclass(frozen=True)
class VerificationPolicy:
    """动作注册、路径分类和保守兜底组成的只读策略。"""

    schema_version: str
    stages: tuple[Stage, ...]
    evidence_statuses: tuple[EvidenceStatus, ...]
    unknown_scope_actions: tuple[str, ...]
    categories: Mapping[str, CategoryPolicy]
    actions: Mapping[str, ActionPolicy]


@dataclass(frozen=True)
class TaskManifest:
    """Schema 与跨字段校验通过后的任务清单。"""

    source_path: Path
    repository_root: Path
    schema_version: str
    task_id: str
    repositories: Mapping[str, RepositorySpec]
    frozen_inputs: Mapping[str, tuple[FrozenInput, ...]]
    change_categories: tuple[str, ...]
    mandatory_actions: tuple[str, ...]
    requested_actions: tuple[str, ...]
    evidence_root: Path


@dataclass(frozen=True)
class ChangedPath:
    """一个仓库差异条目，保留 Git 状态和重命名前路径。"""

    status: str
    path: str
    old_path: str | None = None
    repository: str = "agent"


@dataclass(frozen=True)
class SelectionResult:
    """变更分类、动作并集及每个扩大原因。"""

    changes: tuple[ChangedPath, ...]
    categories: tuple[str, ...]
    selected_actions: tuple[str, ...]
    expansion_reasons: Mapping[str, str]
    reused_actions: tuple[str, ...] = ()


@dataclass(frozen=True)
class RuntimeContext:
    """一次候选运行的解析后上下文；适配器用于隔离真实外部依赖。"""

    manifest: TaskManifest
    policy: VerificationPolicy
    repository_roots: Mapping[str, Path]
    evidence_root: Path
    candidate_id: str
    environ: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    adapters: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))


@dataclass(frozen=True)
class CommandResult:
    """一次动作命令的脱敏执行结果。"""

    action_id: str
    argv: tuple[str, ...]
    cwd: str
    started_at: str
    finished_at: str
    exit_code: int
    stdout_path: str
    timed_out: bool
    verified: bool
    failure_code: str | None = None


@dataclass(frozen=True)
class EvidenceIdentity:
    """动作相关身份；candidate_id 与可复用的 action_identity_id 分开保存。"""

    action_id: str
    candidate_id: str
    action_identity_id: str
    components: Mapping[str, Any]


@dataclass(frozen=True)
class IdentityComparison:
    """两个动作身份的比较结论及具体失效字段。"""

    reusable: bool
    status: EvidenceStatus | None
    changed_fields: tuple[str, ...]


@dataclass(frozen=True)
class PreflightCheck:
    """单个环境探针的结构化结果。"""

    name: str
    status: str
    blocking: bool
    details: Mapping[str, Any]


@dataclass(frozen=True)
class PreflightReport:
    """当前候选和已选动作的预检汇总。"""

    candidate_id: str
    checks: tuple[PreflightCheck, ...]
    blocking_failures: tuple[str, ...]
    environment_identity: str


@dataclass(frozen=True)
class EvidenceRecord:
    """一个动作的新运行、复用、失败或阻塞证据。"""

    evidence_id: str
    action_id: str
    status: EvidenceStatus
    candidate_id: str
    identity_id: str
    verified: bool
    command_exit_code: int | None
    source_evidence_id: str | None = None
    reason: str | None = None
    artifacts: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvidenceIndex:
    """任务候选下所有动作证据的不可变索引。"""

    task_id: str
    candidate_id: str
    records: Mapping[str, EvidenceRecord]


@dataclass(frozen=True)
class FailureRecord:
    """首次失败、分类和后续复验替代关系。"""

    failure_id: str
    action_id: str
    candidate_id: str
    category: str
    reason_code: str
    entered_test_body: bool
    # 新失败默认保持开放；只有通过且动作匹配的复验证据才能填写替代关系。
    superseded_by: str | None = None


@dataclass(frozen=True)
class FailureLedger:
    """失败记录集合；没有 superseded_by 的记录仍然开放。"""

    records: tuple[FailureRecord, ...]


@dataclass(frozen=True)
class ReuseDecision:
    """是否允许复用及其可审计来源。"""

    reusable: bool
    status: EvidenceStatus | None
    source_evidence_id: str | None
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class FinalSummary:
    """所有必需证据闭合后的五维报告输入。"""

    task_id: str
    candidate_id: str
    passed: bool
    dimensions: Mapping[str, str]
    incomplete_actions: tuple[str, ...]


_ALLOWED_HANDLERS = frozenset(
    {
        "python_module",
        "pytest_files",
        "maven_tests",
        "maven_package",
        "gradle_tasks",
        "maestro_flow",
        "internal_check",
    }
)

_ACTION_FIELDS = frozenset(
    {
        "stage",
        "repository",
        "handler",
        "depends_on",
        "resources",
        "preflight",
        "risk_tags",
        "identity_inputs",
        "parallel_safe",
        "timeout_seconds",
        "parameters",
        "required_artifacts",
    }
)


def _read_yaml(path: Path, label: str) -> Mapping[str, Any]:
    """读取一个 UTF-8 YAML 对象，并把语法和顶层类型错误收敛为 ManifestError。"""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ManifestError(f"无法读取{label}: {path}: {type(exc).__name__}") from exc
    if not isinstance(raw, dict):
        raise ManifestError(f"{label}顶层必须是对象: {path}")
    return raw


def _freeze(value: Any) -> Any:
    """递归冻结策略参数，防止动作构造期间修改已审核配置。"""
    if isinstance(value, dict):
        return MappingProxyType({str(key): _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _require_keys(raw: Mapping[str, Any], required: set[str], label: str) -> None:
    """核对必需字段和额外字段，使配置拼写错误尽早失败。"""
    missing = required - set(raw)
    extra = set(raw) - required
    if missing:
        raise ManifestError(f"{label}缺少字段: {','.join(sorted(missing))}")
    if extra:
        raise ManifestError(f"{label}包含未知字段: {','.join(sorted(extra))}")


def _validate_dependency_graph(actions: Mapping[str, ActionPolicy]) -> None:
    """验证所有依赖存在、阶段不逆行且图无环，保证执行顺序确定。"""
    stage_order = {stage: index for index, stage in enumerate(Stage)}
    for action in actions.values():
        for dependency in action.depends_on:
            if dependency not in actions:
                raise ManifestError(f"actions.{action.action_id}.depends_on 引用未知动作: {dependency}")
            if stage_order[actions[dependency].stage] > stage_order[action.stage]:
                raise ManifestError(
                    f"actions.{action.action_id}.depends_on 存在跨阶段逆向依赖: {dependency}"
                )

    visited: set[str] = set()
    active: set[str] = set()

    def visit(action_id: str) -> None:
        """深度遍历动作依赖，并在当前递归栈中发现环时立即拒绝策略。"""
        if action_id in active:
            raise ManifestError(f"动作依赖环: {action_id}")
        if action_id in visited:
            return
        active.add(action_id)
        for dependency in actions[action_id].depends_on:
            visit(dependency)
        active.remove(action_id)
        visited.add(action_id)

    for action_id in actions:
        visit(action_id)


def load_policy(path: Path) -> VerificationPolicy:
    """加载并验证受信动作策略。

    参数：`path` 为策略 YAML。
    返回：不可变 `VerificationPolicy`。
    异常：结构、handler、动作引用或依赖图非法时抛出 `ManifestError`。
    """
    raw = _read_yaml(path, "验收策略")
    _require_keys(
        raw,
        {"schema_version", "stages", "evidence_statuses", "unknown_scope_actions", "categories", "actions"},
        "policy",
    )
    if raw["schema_version"] != "acceptance-policy-v1":
        raise ManifestError("policy.schema_version 必须是 acceptance-policy-v1")

    try:
        stages = tuple(Stage(value) for value in raw["stages"])
        statuses = tuple(EvidenceStatus(value) for value in raw["evidence_statuses"])
    except (TypeError, ValueError) as exc:
        raise ManifestError(f"policy 阶段或证据状态非法: {exc}") from exc
    if stages != tuple(Stage):
        raise ManifestError("policy.stages 必须按 V0—V8 完整排列")
    if statuses != tuple(EvidenceStatus):
        raise ManifestError("policy.evidence_statuses 与固定状态不一致")

    raw_actions = raw["actions"]
    if not isinstance(raw_actions, dict) or not raw_actions:
        raise ManifestError("policy.actions 必须是非空对象")
    actions: dict[str, ActionPolicy] = {}
    for action_id, item in raw_actions.items():
        if not isinstance(item, dict):
            raise ManifestError(f"actions.{action_id} 必须是对象")
        _require_keys(item, set(_ACTION_FIELDS), f"actions.{action_id}")
        if item["handler"] not in _ALLOWED_HANDLERS:
            raise ManifestError(f"actions.{action_id}.handler 未注册: {item['handler']}")
        try:
            stage = Stage(item["stage"])
        except ValueError as exc:
            raise ManifestError(f"actions.{action_id}.stage 未登记: {item['stage']}") from exc
        if not isinstance(item["timeout_seconds"], int) or isinstance(item["timeout_seconds"], bool) or item["timeout_seconds"] <= 0:
            raise ManifestError(f"actions.{action_id}.timeout_seconds 必须是正整数")
        if not isinstance(item["parallel_safe"], bool):
            raise ManifestError(f"actions.{action_id}.parallel_safe 必须是布尔值")

        # 所有序列字段均转为 tuple，参数递归冻结；运行期不能改变审核过的动作。
        actions[action_id] = ActionPolicy(
            action_id=action_id,
            stage=stage,
            repository=str(item["repository"]),
            handler=str(item["handler"]),
            depends_on=tuple(str(value) for value in item["depends_on"]),
            resources=tuple(str(value) for value in item["resources"]),
            preflight=tuple(str(value) for value in item["preflight"]),
            risk_tags=tuple(str(value) for value in item["risk_tags"]),
            identity_inputs=tuple(str(value) for value in item["identity_inputs"]),
            parallel_safe=item["parallel_safe"],
            timeout_seconds=item["timeout_seconds"],
            parameters=_freeze(item["parameters"]),
            required_artifacts=tuple(str(value) for value in item["required_artifacts"]),
        )
    _validate_dependency_graph(actions)

    raw_categories = raw["categories"]
    if not isinstance(raw_categories, dict):
        raise ManifestError("policy.categories 必须是对象")
    categories: dict[str, CategoryPolicy] = {}
    for name, item in raw_categories.items():
        if not isinstance(item, dict):
            raise ManifestError(f"categories.{name} 必须是对象")
        _require_keys(item, {"patterns", "actions"}, f"categories.{name}")
        action_ids = tuple(str(value) for value in item["actions"])
        unknown = set(action_ids) - set(actions)
        if unknown:
            raise ManifestError(f"categories.{name}.actions 引用未知动作: {','.join(sorted(unknown))}")
        patterns = tuple(str(value).replace("\\", "/") for value in item["patterns"])
        if not patterns:
            raise ManifestError(f"categories.{name}.patterns 不能为空")
        categories[name] = CategoryPolicy(name=name, patterns=patterns, actions=action_ids)

    unknown_scope_actions = tuple(str(value) for value in raw["unknown_scope_actions"])
    missing_unknown = set(unknown_scope_actions) - set(actions)
    if missing_unknown:
        raise ManifestError(
            f"policy.unknown_scope_actions 引用未知动作: {','.join(sorted(missing_unknown))}"
        )
    return VerificationPolicy(
        schema_version=raw["schema_version"],
        stages=stages,
        evidence_statuses=statuses,
        unknown_scope_actions=unknown_scope_actions,
        categories=MappingProxyType(categories),
        actions=MappingProxyType(actions),
    )


def _schema_error_path(error: jsonschema.ValidationError) -> str:
    """把 jsonschema 路径转为稳定点号格式，不回显整个输入文档。"""
    return ".".join(str(part) for part in error.absolute_path) or "$"


def _resolve_inside(root: Path, relative: str, field_path: str) -> Path:
    """解析仓库相对路径并阻止盘符、绝对路径和父目录逃逸。"""
    normalized = relative.replace("\\", "/")
    candidate = (root / normalized).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ManifestError(f"{field_path} 逃出仓库根目录") from exc
    return candidate


def _read_frozen_candidate_bytes(
    repository_root: Path,
    source: Path,
    relative: str,
    field_path: str,
) -> bytes:
    """读取冻结文件在当前候选中的可复现检出字节。

    参数：仓库根、已验证位于仓库内的文件、正斜杠相对路径和清单字段路径。
    返回：文件有实质工作区修改或不受 Git 跟踪时返回原始字节；Git 判定干净时
    返回索引对象经当前属性过滤后的字节，使同一候选不受旧工作树残留行尾影响。
    异常：文件不可读，或已确认受 Git 跟踪后无法完成只读查询时抛出
    `ManifestError`；错误只包含字段路径和失败阶段，不回显文件内容。
    """
    try:
        working_bytes = source.read_bytes()
    except OSError as exc:
        raise ManifestError(f"{field_path} 冻结文件不可读: {type(exc).__name__}") from exc

    # 临时目录和未初始化 Git 的仓库仍支持原始字节清单。只有确认文件已进入索引，
    # 才使用后续 Git 结果，避免把 Git 不可用误报为普通摘要漂移。
    try:
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", relative],
            cwd=repository_root,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return working_bytes
    if tracked.returncode != 0:
        return working_bytes

    # `git diff` 会先应用 clean filter。返回 1 表示正文存在实质修改，此时必须核对
    # 工作区原始字节，防止未提交的规格或计划绕过冻结；返回 0 也包含仅行尾残留。
    try:
        difference = subprocess.run(
            ["git", "diff", "--quiet", "--no-ext-diff", "--", relative],
            cwd=repository_root,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ManifestError(f"{field_path} 无法核对 Git 工作区状态") from exc
    if difference.returncode == 1:
        return working_bytes
    if difference.returncode != 0:
        raise ManifestError(f"{field_path} 无法核对 Git 工作区状态")

    # 干净文件以索引对象为候选来源，再应用当前 `.gitattributes` 的检出过滤。
    # 这正是全新 worktree 会得到的字节，也能覆盖属性与功能提交同时快进的旧工作树。
    try:
        filtered = subprocess.run(
            ["git", "cat-file", "--filters", f"--path={relative}", f":{relative}"],
            cwd=repository_root,
            capture_output=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ManifestError(f"{field_path} 无法读取 Git 候选检出字节") from exc
    if filtered.returncode != 0:
        raise ManifestError(f"{field_path} 无法读取 Git 候选检出字节")
    return filtered.stdout


def resolve_authorized_frozen_digest(
    repository_root: Path,
    relative: str,
    frozen_sha: str,
    actual_sha: str,
) -> str:
    """解析冻结摘要或已验收后继，并返回应绑定到本轮证据的真实摘要。

    参数：仓库根、仓库相对路径、历史冻结摘要和当前候选摘要。
    返回：原摘要未变化时返回原摘要；命中精确授权后继时返回当前候选摘要。
    异常：登记文档结构非法、提交未授权或任一摘要不匹配时抛出 `ManifestError`。
    """
    if actual_sha == frozen_sha:
        return actual_sha
    registry_path = (Path(repository_root) / _FROZEN_SUCCESSOR_REGISTRY).resolve()
    if not registry_path.is_file():
        raise ManifestError("冻结摘要与候选检出字节不一致")
    document = _read_yaml(registry_path, "冻结后继登记")
    if (
        set(document) != {"schema_version", "successors"}
        or document.get("schema_version") != "authorized-frozen-successors-v1"
        or not isinstance(document.get("successors"), dict)
    ):
        raise ManifestError("冻结后继登记结构非法")
    successor = document["successors"].get(relative)
    if (
        not isinstance(successor, dict)
        or set(successor) != {"frozen_sha256", "successor_sha256", "authorized_commit"}
        or successor.get("frozen_sha256") != frozen_sha
        or successor.get("successor_sha256") != actual_sha
        or successor.get("authorized_commit") not in _AUTHORIZED_FROZEN_SUCCESSOR_COMMITS
    ):
        raise ManifestError("冻结摘要与候选检出字节不一致")
    return actual_sha


def load_task_manifest(
    path: Path,
    schema_path: Path,
    policy: VerificationPolicy,
) -> TaskManifest:
    """加载任务清单并核对冻结文件真实摘要。

    参数：任务 YAML、JSON Schema 和已验证策略。
    返回：不可变 `TaskManifest`。
    异常：Schema、动作引用、路径或摘要非法时抛出 `ManifestError`。
    """
    raw = _read_yaml(path, "任务清单")
    schema = _read_yaml(schema_path, "任务清单 Schema")
    try:
        jsonschema.validate(raw, schema)
    except jsonschema.ValidationError as exc:
        field_path = _schema_error_path(exc)
        raise ManifestError(f"manifest.{field_path}: {exc.message}") from exc
    except jsonschema.SchemaError as exc:
        raise ManifestError(f"任务清单 Schema 非法: {_schema_error_path(exc)}") from exc

    referenced_actions = tuple(raw["mandatory_actions"]) + tuple(raw["requested_actions"])
    unknown_actions = set(referenced_actions) - set(policy.actions)
    if unknown_actions:
        raise ManifestError(f"manifest 动作未在策略登记: {','.join(sorted(unknown_actions))}")

    repository_root = schema_path.resolve().parents[2]
    frozen_inputs: dict[str, tuple[FrozenInput, ...]] = {}
    for role, entries in raw["frozen_inputs"].items():
        normalized_entries: list[FrozenInput] = []
        for index, entry in enumerate(entries):
            field_path = f"frozen_inputs.{role}[{index}]"
            source = _resolve_inside(repository_root, entry["path"], f"{field_path}.path")
            if not source.is_file():
                raise ManifestError(f"{field_path} 冻结文件不存在: {entry['path']}")
            relative = entry["path"].replace("\\", "/")
            candidate_bytes = _read_frozen_candidate_bytes(
                repository_root,
                source,
                relative,
                field_path,
            )
            actual_sha = hashlib.sha256(candidate_bytes).hexdigest()
            try:
                evidence_sha = resolve_authorized_frozen_digest(
                    repository_root,
                    relative,
                    entry["sha256"],
                    actual_sha,
                )
            except ManifestError as exc:
                raise ManifestError(f"{field_path}.sha256 与候选检出字节不一致") from exc
            normalized_entries.append(
                FrozenInput(
                    role=role,
                    path=relative,
                    # 授权后继必须以本轮真实字节绑定证据，不能继续沿用历史摘要。
                    sha256=evidence_sha,
                    denominator=entry.get("denominator"),
                )
            )
        frozen_inputs[role] = tuple(normalized_entries)

    repositories = {
        name: RepositorySpec(
            name=name,
            root_env=item["root_env"],
            base_commit=item["base_commit"],
        )
        for name, item in raw["repositories"].items()
    }
    return TaskManifest(
        source_path=path.resolve(),
        repository_root=repository_root,
        schema_version=raw["schema_version"],
        task_id=raw["task_id"],
        repositories=MappingProxyType(repositories),
        frozen_inputs=MappingProxyType(frozen_inputs),
        change_categories=tuple(raw["change_categories"]),
        mandatory_actions=tuple(raw["mandatory_actions"]),
        requested_actions=tuple(raw["requested_actions"]),
        evidence_root=Path(raw["evidence_root"]),
    )


def resolve_repository_roots(
    manifest: TaskManifest,
    environ: Mapping[str, str],
) -> dict[str, Path]:
    """从环境变量解析并验证仓库绝对路径。

    只读取清单声明的 `*_ROOT` 值；异常只报告变量名和路径状态，不输出其他环境变量。
    """
    roots: dict[str, Path] = {}
    for name, repository in manifest.repositories.items():
        raw_path = environ.get(repository.root_env)
        if not raw_path:
            raise ManifestError(f"缺少仓库根环境变量: {repository.root_env}")
        root = Path(raw_path).expanduser().resolve()
        if not root.is_dir():
            raise ManifestError(f"仓库根不可用: {repository.root_env}")
        roots[name] = root
    return roots


def immutable_mapping(values: Mapping[str, Any]) -> Mapping[str, Any]:
    """供后续模块创建只读结构，统一避免浅拷贝后被调用方修改。"""
    return MappingProxyType(dict(values))


def ordered_unique(values: Sequence[str]) -> tuple[str, ...]:
    """按首次出现顺序去重，供选择器和依赖展开保持稳定输出。"""
    return tuple(dict.fromkeys(values))
