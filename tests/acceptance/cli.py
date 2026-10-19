"""验收流程 v2 的命令行编排入口。

五个子命令共享同一条可信链：加载策略与清单、解析仓库、选择动作、按依赖预检、构造
身份、顺序执行、原子登记和最终闭合。CLI 默认串行，不接受任务清单提供的 shell 文本，
也不执行 Git 提交、合并、推送或部署。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from tests.acceptance.actions import run_registered_action
from tests.acceptance.evidence import (
    append_failure,
    decide_reuse,
    finalize_evidence,
    persist_evidence_record,
    supersede_failure,
    verify_reuse_sources,
    write_json_atomic,
)
from tests.acceptance.fingerprint import build_evidence_identity, freeze_component
from tests.acceptance.models import (
    EvidenceIdentity,
    EvidenceIndex,
    EvidenceRecord,
    EvidenceStatus,
    ExecutionError,
    FailureLedger,
    FailureRecord,
    FinalizationError,
    ManifestError,
    PreflightCheck,
    PreflightReport,
    RuntimeContext,
    SelectionResult,
    Stage,
    load_policy,
    load_task_manifest,
    resolve_repository_roots,
)
from tests.acceptance.preflight import run_preflight
from tests.acceptance.selection import read_git_changes, select_actions


EXIT_SUCCESS = 0
EXIT_INVALID = 2
EXIT_PREFLIGHT_BLOCKED = 3
EXIT_ACTION_FAILED = 4
EXIT_INCOMPLETE = 5

# 运行身份只允许验收指纹模块认识的非密字段；配置文件不能顺带成为凭证容器。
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
_SENSITIVE_IDENTITY_FRAGMENTS = ("password", "secret", "token", "api_key", "apikey", "credential")


@dataclass(frozen=True)
class CliResult:
    """供命令行 main 和单元测试共同消费的安全结果。"""

    exit_code: int
    summary: Mapping[str, Any]


def _contains_sensitive_identity_key(value: Any) -> bool:
    """递归检查身份元数据键名，避免把密码、令牌或凭证正文写入证据索引。"""
    if isinstance(value, Mapping):
        for key, item in value.items():
            lowered = str(key).lower()
            if any(fragment in lowered for fragment in _SENSITIVE_IDENTITY_FRAGMENTS):
                return True
            if _contains_sensitive_identity_key(item):
                return True
    elif isinstance(value, (list, tuple)):
        return any(_contains_sensitive_identity_key(item) for item in value)
    return False


def _runtime_adapters_from_environment(
    environ: Mapping[str, str],
    adapters: Mapping[str, Any],
) -> Mapping[str, Any]:
    """为真实 CLI 从受信 JSON 装载非密运行身份，同时保留测试或调用方显式适配器。

    参数：当前进程环境和调用方适配器。
    返回：可交给 ``RuntimeContext`` 的新适配器映射。
    异常：文件缺失、结构非法、未知身份字段或敏感键名时抛出 ``ManifestError``。
    """
    merged = dict(adapters)
    raw_path = environ.get("ACCEPTANCE_IDENTITY_CONFIG", "").strip()
    if not raw_path or "identity_values" in merged:
        return MappingProxyType(merged)

    path = Path(raw_path).resolve()
    try:
        payload_bytes = path.read_bytes()
        document = json.loads(payload_bytes.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ManifestError("运行身份配置不可读或不是 UTF-8 JSON") from exc
    if not isinstance(document, Mapping) or not document:
        raise ManifestError("运行身份配置必须是非空对象")
    unknown = set(map(str, document)) - _RUNTIME_IDENTITY_FIELDS
    if unknown:
        raise ManifestError(f"运行身份配置包含未知字段: {','.join(sorted(unknown))}")
    if _contains_sensitive_identity_key(document):
        raise ManifestError("运行身份配置包含敏感字段")

    # 先复用正式规范化器验证值类型；证据只保存规范化后的非密元数据和配置摘要。
    merged["identity_values"] = freeze_component(document)
    environment_identity = dict(merged.get("environment_identity_values", {}))
    environment_identity["identity_config_sha256"] = hashlib.sha256(payload_bytes).hexdigest()
    merged["environment_identity_values"] = MappingProxyType(environment_identity)
    return MappingProxyType(merged)


def _default_policy_path() -> Path:
    """返回版本库内默认策略路径，不依赖调用方当前目录。"""
    return Path(__file__).resolve().parents[2] / "config/acceptance/verification-policy.yaml"


def _default_schema_path() -> Path:
    """返回版本库内默认清单 Schema 路径。"""
    return Path(__file__).resolve().parents[2] / "config/acceptance/task-manifest.schema.yaml"


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    """为每个子命令登记清单、策略和 Schema 参数。"""
    parser.add_argument("manifest", type=Path, help="任务清单 YAML 路径")
    parser.add_argument("--policy", type=Path, default=_default_policy_path())
    parser.add_argument("--schema", type=Path, default=_default_schema_path())


def build_parser() -> argparse.ArgumentParser:
    """构造五个子命令和固定参数边界。"""
    parser = argparse.ArgumentParser(prog="python -m tests.acceptance.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="校验策略、清单、摘要和仓库根")
    _add_common_arguments(validate)

    for name in ("preflight", "select"):
        command = subparsers.add_parser(name, help=f"执行 {name} 阶段")
        _add_common_arguments(command)
        command.add_argument("--base", help="单仓任务的基线 Git ref 覆盖")
        command.add_argument("--candidate", default="HEAD", help="候选 Git ref，默认 HEAD")

    run = subparsers.add_parser("run", help="按阶段或动作子集顺序执行")
    _add_common_arguments(run)
    run.add_argument("--base", help="单仓任务的基线 Git ref 覆盖")
    run.add_argument("--candidate", default="HEAD", help="候选 Git ref，默认 HEAD")
    limit = run.add_mutually_exclusive_group()
    limit.add_argument("--through", choices=[stage.value for stage in Stage], default="V8")
    # 每个 --actions 接收一个 ID，可重复传入；固定单值避免吞掉后面的 manifest 位置参数。
    limit.add_argument("--actions", action="append", help="只执行已选动作及其依赖，可重复")

    finalize = subparsers.add_parser("finalize", help="核对必需证据并生成最终摘要")
    _add_common_arguments(finalize)
    return parser


def _resolve_git_commit(root: Path, ref: str) -> str:
    """把 Git ref 解析为完整提交号；失败不能退回未经验证的原字符串。"""
    completed = subprocess.run(
        ["git", "rev-parse", "--verify", f"{ref}^{{commit}}"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        shell=False,
    )
    commit = completed.stdout.strip()
    if completed.returncode != 0 or len(commit) != 40:
        raise ManifestError(f"无法解析候选 Git ref: {ref}")
    return commit


def _candidate_id(roots: Mapping[str, Path], ref: str) -> tuple[str, Mapping[str, str]]:
    """解析每个仓库候选；多仓使用稳定 JSON 摘要，单仓直接使用提交号。"""
    commits = {name: _resolve_git_commit(root, ref) for name, root in roots.items()}
    if len(commits) == 1:
        candidate_id = next(iter(commits.values()))
    else:
        from tests.acceptance.fingerprint import canonical_sha256

        candidate_id = canonical_sha256(commits)
    return candidate_id, MappingProxyType(commits)


def _load_runtime(
    args: argparse.Namespace,
    environ: Mapping[str, str],
    adapters: Mapping[str, Any],
) -> RuntimeContext:
    """加载受信策略和清单，解析仓库根及候选身份。"""
    policy = load_policy(args.policy.resolve())
    manifest = load_task_manifest(args.manifest.resolve(), args.schema.resolve(), policy)
    roots = resolve_repository_roots(manifest, environ)
    candidate_ref = getattr(args, "candidate", "HEAD")
    candidate_id, commits = _candidate_id(roots, candidate_ref)
    merged_adapters = dict(adapters)
    merged_adapters["candidate_commits"] = commits
    evidence_root = (manifest.repository_root / manifest.evidence_root).resolve()
    return RuntimeContext(
        manifest=manifest,
        policy=policy,
        repository_roots=MappingProxyType(roots),
        evidence_root=evidence_root,
        candidate_id=candidate_id,
        environ=MappingProxyType(dict(environ)),
        adapters=MappingProxyType(merged_adapters),
    )


def _manifest_snapshot(context: RuntimeContext) -> Mapping[str, Any]:
    """生成不含环境变量值的 V0 清单快照。"""
    manifest = context.manifest
    return {
        "schema_version": manifest.schema_version,
        "task_id": manifest.task_id,
        "candidate_id": context.candidate_id,
        "repositories": {
            name: {
                "root_env": repository.root_env,
                "base_commit": repository.base_commit,
                "candidate_commit": context.adapters["candidate_commits"][name],
            }
            for name, repository in manifest.repositories.items()
        },
        "frozen_inputs": manifest.frozen_inputs,
        "change_categories": manifest.change_categories,
        "mandatory_actions": manifest.mandatory_actions,
        "requested_actions": manifest.requested_actions,
        "evidence_root": manifest.evidence_root,
        "secret_environment": {
            name: bool(context.environ.get(name))
            for name in sorted(context.environ)
            if any(marker in name.upper() for marker in ("PASSWORD", "SECRET", "TOKEN", "API_KEY", "JWT"))
        },
    }


def _write_manifest(context: RuntimeContext) -> None:
    """原子写入当前候选的安全清单快照。"""
    write_json_atomic(context.evidence_root / "manifest.json", _manifest_snapshot(context))


def _collect_changes(
    context: RuntimeContext,
    *,
    base_override: str | None,
    candidate_ref: str,
) -> tuple[Any, ...]:
    """读取每个仓库差异；测试适配器可替代 Git 读取但不能替代选择逻辑。"""
    if base_override and len(context.repository_roots) != 1:
        raise ManifestError("--base 只能用于单仓任务")
    reader = context.adapters.get("git_changes", read_git_changes)
    changes: list[Any] = []
    for name, repository in context.manifest.repositories.items():
        base = base_override or repository.base_commit
        candidate = context.adapters["candidate_commits"][name]
        try:
            rows = reader(
                context.repository_roots[name],
                base,
                candidate,
                repository=name,
            )
        except TypeError:
            # 兼容只接受位置参数的最小测试适配器；生产读取器始终走上面的显式 repository。
            rows = reader(context.repository_roots[name], base, candidate)
        changes.extend(rows)
    return tuple(changes)


def _selection_for_context(
    context: RuntimeContext,
    *,
    base_override: str | None,
    candidate_ref: str,
) -> SelectionResult:
    """执行差异读取和保守动作选择。"""
    changes = _collect_changes(
        context, base_override=base_override, candidate_ref=candidate_ref
    )
    return select_actions(context.manifest, context.policy, changes)


def _selection_json(selection: SelectionResult) -> Mapping[str, Any]:
    """转换选择结果为固定 JSON 结构。"""
    return {
        "changes": selection.changes,
        "categories": selection.categories,
        "selected_actions": selection.selected_actions,
        "expansion_reasons": selection.expansion_reasons,
        "reused_actions": selection.reused_actions,
    }


def _write_selection(context: RuntimeContext, selection: SelectionResult) -> None:
    """原子写入 V0 选择证据。"""
    write_json_atomic(context.evidence_root / "selection.json", _selection_json(selection))


def _load_json(path: Path) -> Any:
    """读取 UTF-8 JSON；缺失或破损由调用方按阶段转换为固定退出码。"""
    return json.loads(path.read_text(encoding="utf-8"))


def _load_preflight(path: Path) -> PreflightReport | None:
    """读取上次预检，供同候选静态工具结果复用。"""
    if not path.is_file():
        return None
    raw = _load_json(path)
    checks = tuple(
        PreflightCheck(
            name=str(item["name"]),
            status=str(item["status"]),
            blocking=bool(item["blocking"]),
            details=freeze_component(item.get("details", {})),
        )
        for item in raw["checks"]
    )
    return PreflightReport(
        candidate_id=str(raw["candidate_id"]),
        checks=checks,
        blocking_failures=tuple(raw.get("blocking_failures", ())),
        environment_identity=str(raw["environment_identity"]),
    )


def _preflight_json(report: PreflightReport) -> Mapping[str, Any]:
    """转换预检报告为固定顶层结构。"""
    return {
        "candidate_id": report.candidate_id,
        "environment_identity": report.environment_identity,
        "blocking_failures": report.blocking_failures,
        "checks": report.checks,
    }


def _run_and_write_preflight(
    context: RuntimeContext,
    selection: SelectionResult,
) -> PreflightReport:
    """执行裁剪后的预检并原子保存；动态检查由 preflight 模块保证重做。"""
    path = context.evidence_root / "preflight.json"
    try:
        previous = _load_preflight(path)
    except (OSError, ValueError, KeyError, TypeError):
        previous = None
    report = run_preflight(selection, context, previous=previous)
    write_json_atomic(path, _preflight_json(report))
    return report


def _dependency_subset(
    requested: Sequence[str],
    full_selection: SelectionResult,
    context: RuntimeContext,
) -> SelectionResult:
    """验证动作子集属于已选集合，并递归补齐所有依赖。"""
    selected = set(full_selection.selected_actions)
    for action_id in requested:
        if action_id not in context.policy.actions:
            raise ManifestError(f"--actions 包含未知动作: {action_id}")
        if action_id not in selected:
            raise ManifestError(f"--actions 包含未选动作: {action_id}")
    expanded = set(requested)
    pending = list(requested)
    while pending:
        action_id = pending.pop()
        for dependency in context.policy.actions[action_id].depends_on:
            if dependency not in selected:
                raise ManifestError(f"动作依赖未在完整选择中: {dependency}")
            if dependency not in expanded:
                expanded.add(dependency)
                pending.append(dependency)
    ordered = tuple(action for action in full_selection.selected_actions if action in expanded)
    return SelectionResult(
        changes=full_selection.changes,
        categories=full_selection.categories,
        selected_actions=ordered,
        expansion_reasons=full_selection.expansion_reasons,
    )


def _stage_subset(
    through: str,
    full_selection: SelectionResult,
    context: RuntimeContext,
) -> SelectionResult:
    """在预检前按阶段上限裁剪动作，昂贵后续阶段不会被探测或执行。"""
    maximum = list(context.policy.stages).index(Stage(through))
    actions = tuple(
        action_id
        for action_id in full_selection.selected_actions
        if list(context.policy.stages).index(context.policy.actions[action_id].stage) <= maximum
    )
    return SelectionResult(
        changes=full_selection.changes,
        categories=full_selection.categories,
        selected_actions=actions,
        expansion_reasons=full_selection.expansion_reasons,
    )


def _load_index(path: Path, task_id: str, candidate_id: str) -> EvidenceIndex:
    """读取当前证据索引；候选变化时保留来源供身份比较，但不直接沿用记录。"""
    if not path.is_file():
        return EvidenceIndex(task_id, candidate_id, MappingProxyType({}))
    raw = _load_json(path)
    records: dict[str, EvidenceRecord] = {}
    for action_id, item in raw.get("records", {}).items():
        records[action_id] = EvidenceRecord(
            evidence_id=str(item["evidence_id"]),
            action_id=str(item["action_id"]),
            status=EvidenceStatus(item["status"]),
            candidate_id=str(item["candidate_id"]),
            identity_id=str(item["identity_id"]),
            verified=bool(item["verified"]),
            command_exit_code=item.get("command_exit_code"),
            source_evidence_id=item.get("source_evidence_id"),
            reason=item.get("reason"),
            artifacts=tuple(item.get("artifacts", ())),
        )
    return EvidenceIndex(str(raw.get("task_id", task_id)), str(raw.get("candidate_id", candidate_id)), MappingProxyType(records))


def _load_identities(path: Path) -> Mapping[str, EvidenceIdentity]:
    """读取上次动作身份明细，使跨候选不受影响复用可逐字段证明。"""
    if not path.is_file():
        return MappingProxyType({})
    raw = _load_json(path)
    identities = {
        action_id: EvidenceIdentity(
            action_id=str(item["action_id"]),
            candidate_id=str(item["candidate_id"]),
            action_identity_id=str(item["action_identity_id"]),
            components=freeze_component(item.get("components", {})),
        )
        for action_id, item in raw.get("identities", {}).items()
    }
    return MappingProxyType(identities)


def _load_ledger(path: Path) -> FailureLedger:
    """读取失败台账；首次运行返回空台账。"""
    if not path.is_file():
        return FailureLedger(())
    raw = _load_json(path)
    return FailureLedger(
        tuple(
            FailureRecord(
                failure_id=str(item["failure_id"]),
                action_id=str(item["action_id"]),
                candidate_id=str(item["candidate_id"]),
                category=str(item["category"]),
                reason_code=str(item["reason_code"]),
                entered_test_body=bool(item["entered_test_body"]),
                superseded_by=item.get("superseded_by"),
            )
            for item in raw.get("records", ())
        )
    )


def _write_run_state(
    context: RuntimeContext,
    index: EvidenceIndex,
    identities: Mapping[str, EvidenceIdentity],
    ledger: FailureLedger,
) -> None:
    """每个动作后原子写入恢复所需状态，进程中断不会丢失此前有效证据。"""
    write_json_atomic(context.evidence_root / "evidence-index.json", index)
    write_json_atomic(context.evidence_root / "identities.json", {"identities": identities})
    write_json_atomic(context.evidence_root / "failure-ledger.json", ledger)


def _identity_for_action(action: Any, context: RuntimeContext) -> EvidenceIdentity:
    """调用测试身份适配器或生产指纹构造器。"""
    builder = context.adapters.get("identity_builder")
    return builder(action, context) if callable(builder) else build_evidence_identity(action, context)


def _execute_action(action: Any, context: RuntimeContext) -> Any:
    """调用测试动作适配器或安全注册执行器。"""
    runner = context.adapters.get("action_runner")
    return runner(action, context) if callable(runner) else run_registered_action(action, context)


def _replace_record(index: EvidenceIndex, record: EvidenceRecord, candidate_id: str) -> EvidenceIndex:
    """在当前候选索引中替换一个动作的最新状态，其余当前候选记录保持不变。"""
    records = {
        action_id: item
        for action_id, item in index.records.items()
        if item.candidate_id == candidate_id
    }
    records[record.action_id] = record
    return EvidenceIndex(index.task_id, candidate_id, MappingProxyType(records))


def _close_action_failures(
    ledger: FailureLedger,
    action_id: str,
    record: EvidenceRecord,
) -> FailureLedger:
    """成功复验后闭合该动作全部开放失败，其他动作失败保持开放。"""
    result = ledger
    for failure in ledger.records:
        if failure.action_id == action_id and failure.superseded_by is None:
            result = supersede_failure(result, failure.failure_id, record)
    return result


def _has_traceable_reuse_source(
    context: RuntimeContext,
    source_record: EvidenceRecord,
) -> bool:
    """确认候选复用来源已经持久化，且整条来源链可追溯到真实新运行。

    旧版运行只在 ``evidence-index.json`` 保存最新记录，没有按 ``evidence_id`` 留存历史。
    这类记录仍可帮助恢复状态，但不能继续作为复用依据；返回 ``False`` 会让调用方安全重跑
    当前动作，随后生成完整的新证据链。损坏、身份不一致和断链也采用同一保守策略。
    """
    # 构造一条仅用于校验的复用记录，让统一验证器从候选来源开始检查全部祖先。
    probe = EvidenceRecord(
        evidence_id=f"reuse-probe-{source_record.evidence_id}",
        action_id=source_record.action_id,
        status=EvidenceStatus.REUSED_EXACT,
        candidate_id=context.candidate_id,
        identity_id=source_record.identity_id,
        verified=True,
        command_exit_code=None,
        source_evidence_id=source_record.evidence_id,
        artifacts=source_record.artifacts,
    )
    probe_index = EvidenceIndex(
        context.manifest.task_id,
        context.candidate_id,
        MappingProxyType({source_record.action_id: probe}),
    )
    try:
        verify_reuse_sources(probe_index, context.evidence_root / "records")
    except FinalizationError:
        return False
    return True


def _run_actions(
    context: RuntimeContext,
    execution_selection: SelectionResult,
) -> tuple[int, Mapping[str, Any]]:
    """顺序处理身份复用和动作执行，并在每步后保存可恢复状态。"""
    index_path = context.evidence_root / "evidence-index.json"
    identity_path = context.evidence_root / "identities.json"
    ledger_path = context.evidence_root / "failure-ledger.json"
    previous_index = _load_index(index_path, context.manifest.task_id, context.candidate_id)
    previous_identities = _load_identities(identity_path)
    ledger = _load_ledger(ledger_path)
    current_records = {
        action_id: record
        for action_id, record in previous_index.records.items()
        if record.candidate_id == context.candidate_id
    }
    index = EvidenceIndex(
        context.manifest.task_id,
        context.candidate_id,
        MappingProxyType(current_records),
    )
    identities: dict[str, EvidenceIdentity] = dict(previous_identities)
    executed: list[str] = []
    reused: list[str] = []
    failed: list[str] = []
    stages: list[str] = []

    for action_id in execution_selection.selected_actions:
        action = context.policy.actions[action_id]
        if action.stage.value not in stages:
            stages.append(action.stage.value)
        identity = _identity_for_action(action, context)
        source_record = previous_index.records.get(action_id)
        source_identity = previous_identities.get(action_id)
        if source_record and source_identity and _has_traceable_reuse_source(context, source_record):
            decision = decide_reuse(source_record, source_identity, identity)
        else:
            decision = None

        if decision and decision.reusable:
            record = EvidenceRecord(
                evidence_id=f"evidence-{uuid.uuid4().hex}",
                action_id=action_id,
                status=decision.status,
                candidate_id=context.candidate_id,
                identity_id=identity.action_identity_id,
                verified=True,
                command_exit_code=None,
                source_evidence_id=decision.source_evidence_id,
                reason=decision.reasons[0] if decision.reasons else None,
                artifacts=source_record.artifacts,
            )
            reused.append(action_id)
            index = _replace_record(index, record, context.candidate_id)
            identities[action_id] = identity
            ledger = _close_action_failures(ledger, action_id, record)
            persist_evidence_record(context.evidence_root / "records", record)
            _write_run_state(context, index, identities, ledger)
            continue

        result = _execute_action(action, context)
        executed.append(action_id)
        passed = result.exit_code == 0 and result.verified and not result.timed_out
        evidence_id = f"evidence-{uuid.uuid4().hex}"
        record = EvidenceRecord(
            evidence_id=evidence_id,
            action_id=action_id,
            status=EvidenceStatus.NEW_RUN if passed else EvidenceStatus.FAILED,
            candidate_id=context.candidate_id,
            identity_id=identity.action_identity_id,
            verified=passed,
            command_exit_code=result.exit_code,
            reason=result.failure_code,
            artifacts=tuple(action.required_artifacts),
        )
        index = _replace_record(index, record, context.candidate_id)
        identities[action_id] = identity
        persist_evidence_record(context.evidence_root / "records", record)
        write_json_atomic(context.evidence_root / "commands" / f"{evidence_id}.json", result)
        if passed:
            ledger = _close_action_failures(ledger, action_id, record)
        else:
            failed.append(action_id)
            category = "environment" if result.timed_out else "product"
            failure = FailureRecord(
                failure_id=f"failure-{uuid.uuid4().hex}",
                action_id=action_id,
                candidate_id=context.candidate_id,
                category=category,
                reason_code=result.failure_code or "action_failed",
                entered_test_body=not result.timed_out,
            )
            ledger = append_failure(ledger, failure)
        _write_run_state(context, index, identities, ledger)
        # 依赖动作失败后停止本轮，下游没有可信前置，保留尚未执行状态供恢复。
        if not passed:
            break

    code = EXIT_ACTION_FAILED if failed else EXIT_SUCCESS
    return code, {
        "status": "failed" if failed else "passed",
        "candidate_id": context.candidate_id,
        "executed_actions": executed,
        "reused_actions": reused,
        "failed_actions": failed,
        "executed_stages": stages,
        "evidence_root": str(context.evidence_root),
    }


def _load_selection(path: Path) -> SelectionResult:
    """读取 select/run 保存的完整选择结果，供 finalize 确认必需集合。"""
    raw = _load_json(path)
    from tests.acceptance.models import ChangedPath

    changes = tuple(
        ChangedPath(
            status=str(item["status"]),
            path=str(item["path"]),
            old_path=item.get("old_path"),
            repository=str(item.get("repository", "agent")),
        )
        for item in raw.get("changes", ())
    )
    return SelectionResult(
        changes=changes,
        categories=tuple(raw.get("categories", ())),
        selected_actions=tuple(raw.get("selected_actions", ())),
        expansion_reasons=freeze_component(raw.get("expansion_reasons", {})),
        reused_actions=tuple(raw.get("reused_actions", ())),
    )


def _command_validate(context: RuntimeContext) -> CliResult:
    """完成 V0 静态校验，不调用任何探针或动作。"""
    _write_manifest(context)
    return CliResult(
        EXIT_SUCCESS,
        MappingProxyType(
            {
                "status": "valid",
                "task_id": context.manifest.task_id,
                "candidate_id": context.candidate_id,
                "evidence_root": str(context.evidence_root),
            }
        ),
    )


def _command_select(context: RuntimeContext, args: argparse.Namespace) -> CliResult:
    """完成 Git 差异分类和保守动作选择，不访问外部服务。"""
    _write_manifest(context)
    selection = _selection_for_context(
        context, base_override=args.base, candidate_ref=args.candidate
    )
    _write_selection(context, selection)
    return CliResult(
        EXIT_SUCCESS,
        MappingProxyType(
            {
                "status": "selected",
                "categories": list(selection.categories),
                "selected_actions": list(selection.selected_actions),
                "evidence_root": str(context.evidence_root),
            }
        ),
    )


def _command_preflight(context: RuntimeContext, args: argparse.Namespace) -> CliResult:
    """对完整已选集合执行依赖裁剪预检。"""
    selection_result = _command_select(context, args)
    selection = _load_selection(context.evidence_root / "selection.json")
    report = _run_and_write_preflight(context, selection)
    blocked = bool(report.blocking_failures)
    return CliResult(
        EXIT_PREFLIGHT_BLOCKED if blocked else EXIT_SUCCESS,
        MappingProxyType(
            {
                "status": "blocked" if blocked else "passed",
                "blocking_failures": list(report.blocking_failures),
                "selected_actions": selection_result.summary["selected_actions"],
                "evidence_root": str(context.evidence_root),
            }
        ),
    )


def _command_run(context: RuntimeContext, args: argparse.Namespace) -> CliResult:
    """按阶段或动作子集执行预检、身份复用和顺序动作。"""
    _write_manifest(context)
    full_selection = _selection_for_context(
        context, base_override=args.base, candidate_ref=args.candidate
    )
    _write_selection(context, full_selection)
    if args.actions:
        execution_selection = _dependency_subset(args.actions, full_selection, context)
    else:
        execution_selection = _stage_subset(args.through, full_selection, context)
    report = _run_and_write_preflight(context, execution_selection)
    if report.blocking_failures:
        return CliResult(
            EXIT_PREFLIGHT_BLOCKED,
            MappingProxyType(
                {
                    "status": "blocked",
                    "blocking_failures": list(report.blocking_failures),
                    "evidence_root": str(context.evidence_root),
                }
            ),
        )
    code, summary = _run_actions(context, execution_selection)
    return CliResult(code, MappingProxyType(dict(summary)))


def _command_finalize(context: RuntimeContext) -> CliResult:
    """读取结构化状态并执行最终证据闭合；缺文件统一视为不完整。"""
    try:
        selection = _load_selection(context.evidence_root / "selection.json")
        index = _load_index(
            context.evidence_root / "evidence-index.json",
            context.manifest.task_id,
            context.candidate_id,
        )
        ledger = _load_ledger(context.evidence_root / "failure-ledger.json")
        if index.candidate_id != context.candidate_id:
            raise FinalizationError("evidence-index candidate 与当前候选不一致")
        verify_reuse_sources(index, context.evidence_root / "records")
        summary = finalize_evidence(context.manifest, selection, index, ledger)
    except (OSError, ValueError, KeyError, TypeError, FinalizationError) as exc:
        return CliResult(
            EXIT_INCOMPLETE,
            MappingProxyType(
                {
                    "status": "incomplete",
                    "error_type": type(exc).__name__,
                    "evidence_root": str(context.evidence_root),
                }
            ),
        )
    write_json_atomic(context.evidence_root / "final-summary.json", summary)
    return CliResult(
        EXIT_SUCCESS,
        MappingProxyType(
            {
                "status": "passed",
                "candidate_id": summary.candidate_id,
                "dimensions": dict(summary.dimensions),
                "evidence_root": str(context.evidence_root),
            }
        ),
    )


def invoke(
    argv: Sequence[str],
    *,
    environ: Mapping[str, str] | None = None,
    adapters: Mapping[str, Any] | None = None,
) -> CliResult:
    """执行一个 CLI 请求并把所有预期失败映射到固定退出码。"""
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv))
        effective_environ = environ or os.environ
        effective_adapters = _runtime_adapters_from_environment(
            effective_environ,
            adapters or {},
        )
        context = _load_runtime(args, effective_environ, effective_adapters)
        if args.command == "validate":
            return _command_validate(context)
        if args.command == "select":
            return _command_select(context, args)
        if args.command == "preflight":
            return _command_preflight(context, args)
        if args.command == "run":
            return _command_run(context, args)
        if args.command == "finalize":
            return _command_finalize(context)
        raise ManifestError(f"未知子命令: {args.command}")
    except SystemExit:
        return CliResult(EXIT_INVALID, MappingProxyType({"status": "invalid", "error_type": "ArgumentError"}))
    except (ManifestError, ExecutionError, ValueError, OSError) as exc:
        return CliResult(
            EXIT_INVALID,
            MappingProxyType({"status": "invalid", "error_type": type(exc).__name__}),
        )


def main(argv: Sequence[str] | None = None) -> int:
    """命令行入口：标准输出仅打印一行 JSON 摘要和安全证据路径。"""
    result = invoke(sys.argv[1:] if argv is None else argv)
    print(json.dumps(dict(result.summary), ensure_ascii=False, sort_keys=True))
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
