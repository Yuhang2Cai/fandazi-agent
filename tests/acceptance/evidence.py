"""验收证据索引、失败台账、原子持久化与最终闭合门禁。

本模块只相信结构化字段：动作状态、候选身份、命令退出码、验证标记和复用来源链。
它不扫描日志中的成功词，也不执行提交、合并、推送或部署。任何必需动作不完整、开放
失败未闭合或复用链不可信时，最终汇总都会拒绝生成通过结论。
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import fields, is_dataclass, replace
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from tests.acceptance.fingerprint import compare_identity, freeze_component
from tests.acceptance.models import (
    EvidenceIdentity,
    EvidenceIndex,
    EvidenceRecord,
    EvidenceStatus,
    FailureLedger,
    FailureRecord,
    FinalSummary,
    FinalizationError,
    ReuseDecision,
    SelectionResult,
)


_PASSING_STATUSES = frozenset(
    {EvidenceStatus.NEW_RUN, EvidenceStatus.REUSED_EXACT, EvidenceStatus.REUSED_UNAFFECTED}
)
_FAILURE_CATEGORIES = frozenset(
    {"product", "acceptance_driver", "environment", "external_interface"}
)
_DOCUMENT_NAMES = MappingProxyType(
    {
        "manifest": "manifest.json",
        "preflight": "preflight.json",
        "selection": "selection.json",
        "evidence_index": "evidence-index.json",
        "failure_ledger": "failure-ledger.json",
        "final_summary": "final-summary.json",
    }
)


class EvidenceGuardError(AssertionError):
    """表示 V2 故意错误命中了一个确定门禁原因码。"""

    def __init__(self, reason_code: str, message: str) -> None:
        """保存机器可判定原因码，同时提供中文诊断信息。"""
        super().__init__(message)
        self.reason_code = reason_code


def _json_value(value: Any) -> Any:
    """递归转换领域对象为稳定 JSON 值，不使用会复制 MappingProxyType 的 asdict。"""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: _json_value(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in sorted(value.items(), key=lambda row: str(row[0]))}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"证据包含不可序列化类型: {type(value).__name__}")


def write_json_atomic(path: Path, value: Any) -> None:
    """以 UTF-8 临时文件和 ``os.replace`` 原子写入结构化证据。

    参数：目标路径和可转换为 JSON 的领域对象。
    副作用：创建父目录；成功后目标文件完整替换，临时文件删除。
    异常：编码、落盘或替换失败会原样抛出，且尽力清理本次临时文件。
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    payload = json.dumps(
        _json_value(value),
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
        allow_nan=False,
    ) + "\n"
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        # 替换失败时只清理本次唯一临时文件，不触碰既有证据。
        if temporary.exists():
            temporary.unlink()


def new_evidence_index(task_id: str, candidate_id: str) -> EvidenceIndex:
    """创建空的只读证据索引，供 CLI 按动作逐项登记。"""
    if not task_id or not candidate_id:
        raise FinalizationError("task_id 和 candidate_id 不能为空")
    return EvidenceIndex(task_id, candidate_id, MappingProxyType({}))


def _validate_passing_record(record: EvidenceRecord) -> None:
    """验证一条拟作为通过依据的记录，失败时给出具体结构字段。"""
    if record.status not in _PASSING_STATUSES:
        raise FinalizationError(f"{record.action_id} status={record.status.value} 不是通过证据")
    if not record.verified:
        raise FinalizationError(f"{record.action_id} verified=false")
    if not record.identity_id:
        raise FinalizationError(f"{record.action_id} identity_id 为空")
    if record.status == EvidenceStatus.NEW_RUN:
        if record.command_exit_code != 0:
            raise FinalizationError(
                f"{record.action_id} command_exit_code={record.command_exit_code}，新运行未成功"
            )
        if record.source_evidence_id is not None:
            raise FinalizationError(f"{record.action_id} new_run 不应声明复用来源")
    else:
        if not record.source_evidence_id:
            raise FinalizationError(f"{record.action_id} 复用记录缺少 source_evidence_id")
        if record.command_exit_code is not None:
            raise FinalizationError(f"{record.action_id} 复用记录不应伪造命令退出码")


def register_evidence(index: EvidenceIndex, record: EvidenceRecord) -> EvidenceIndex:
    """把一条记录登记到索引；同动作重复写入被精确拒绝。

    修复或恢复必须显式创建新索引并保留旧证据文件，不能在同一索引中覆盖历史记录。
    """
    if record.action_id in index.records:
        raise EvidenceGuardError("duplicate_write", f"动作重复写入证据: {record.action_id}")
    if record.candidate_id != index.candidate_id:
        raise FinalizationError(f"{record.action_id} candidate 与索引不一致")
    records = dict(index.records)
    records[record.action_id] = record
    return EvidenceIndex(index.task_id, index.candidate_id, MappingProxyType(records))


def decide_reuse(
    source_record: EvidenceRecord,
    source_identity: EvidenceIdentity,
    current_identity: EvidenceIdentity,
) -> ReuseDecision:
    """核对来源记录和动作身份，返回带来源链的复用决定。"""
    if source_record.status not in _PASSING_STATUSES or not source_record.verified:
        return ReuseDecision(False, None, None, ("source_not_verified",))
    if source_record.action_id != source_identity.action_id:
        return ReuseDecision(False, None, None, ("source_action_mismatch",))
    if source_record.identity_id != source_identity.action_identity_id:
        return ReuseDecision(False, None, None, ("source_identity_mismatch",))
    if source_record.status == EvidenceStatus.NEW_RUN and source_record.command_exit_code != 0:
        return ReuseDecision(False, None, None, ("source_command_failed",))

    comparison = compare_identity(source_identity, current_identity)
    if not comparison.reusable:
        reasons = tuple(f"identity_changed:{field}" for field in comparison.changed_fields)
        return ReuseDecision(False, None, None, reasons or ("identity_mismatch",))
    return ReuseDecision(
        True,
        comparison.status,
        source_record.evidence_id,
        ("identity_exact" if comparison.status == EvidenceStatus.REUSED_EXACT else "inputs_unaffected",),
    )


def append_failure(ledger: FailureLedger, record: FailureRecord) -> FailureLedger:
    """追加一条首次失败，拒绝重复 ID、未知分类和空原因码。"""
    if record.category not in _FAILURE_CATEGORIES:
        raise FinalizationError(f"失败分类非法: {record.category}")
    if not record.reason_code:
        raise FinalizationError("失败 reason_code 不能为空")
    if any(item.failure_id == record.failure_id for item in ledger.records):
        raise EvidenceGuardError("duplicate_write", f"失败 ID 重复: {record.failure_id}")
    return FailureLedger(ledger.records + (record,))


def supersede_failure(
    ledger: FailureLedger,
    failure_id: str,
    retest_record: EvidenceRecord,
) -> FailureLedger:
    """用通过的复验证据闭合一条指定失败，不影响其他开放失败。"""
    _validate_passing_record(retest_record)
    updated: list[FailureRecord] = []
    found = False
    for failure in ledger.records:
        if failure.failure_id != failure_id:
            updated.append(failure)
            continue
        found = True
        if failure.superseded_by is not None:
            raise FinalizationError(f"失败已闭合: {failure_id}")
        if failure.action_id != retest_record.action_id:
            raise FinalizationError(f"复验动作与失败不一致: {failure_id}")
        updated.append(replace(failure, superseded_by=retest_record.evidence_id))
    if not found:
        raise FinalizationError(f"待闭合失败不存在: {failure_id}")
    return FailureLedger(tuple(updated))


def _required_actions(manifest: Any, selection: SelectionResult) -> tuple[str, ...]:
    """取清单必需项与选择结果并集；选择器只能扩大，不能缩小清单。"""
    mandatory = tuple(getattr(manifest, "mandatory_actions", ()))
    return tuple(dict.fromkeys((*mandatory, *selection.selected_actions)))


def _dimension_members(action_id: str) -> tuple[str, ...]:
    """按动作语义映射五维报告；一个动作可同时支持多个维度。"""
    dimensions: list[str] = []
    if any(marker in action_id for marker in ("directed", "combination", "intent13", "context")) or action_id.startswith("quality."):
        dimensions.append("requirement_compliance")
    if action_id.startswith("acceptance.") or "full-regression" in action_id:
        dimensions.append("code_quality")
    if action_id.startswith("live.") or action_id.startswith("ui."):
        dimensions.append("actual_runtime")
    if any(marker in action_id for marker in ("isolated-build", "assemble", "full-regression")):
        dimensions.append("source_buildability")
    if action_id.startswith("performance."):
        dimensions.append("applicable_performance")
    return tuple(dimensions)


def _record_from_json(raw: Mapping[str, Any]) -> EvidenceRecord:
    """把持久化 JSON 恢复为证据记录，并由枚举拒绝未知状态。"""
    return EvidenceRecord(
        evidence_id=str(raw["evidence_id"]),
        action_id=str(raw["action_id"]),
        status=EvidenceStatus(raw["status"]),
        candidate_id=str(raw["candidate_id"]),
        identity_id=str(raw["identity_id"]),
        verified=bool(raw["verified"]),
        command_exit_code=raw.get("command_exit_code"),
        source_evidence_id=raw.get("source_evidence_id"),
        reason=raw.get("reason"),
        artifacts=tuple(raw.get("artifacts", ())),
    )


def persist_evidence_record(records_root: Path, record: EvidenceRecord) -> None:
    """按不可变 evidence_id 保存一代动作记录，供后续复用链追溯。"""
    path = Path(records_root) / f"{record.evidence_id}.json"
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if _record_from_json(existing) != record:
            raise FinalizationError(f"证据 ID 已存在且内容冲突: {record.evidence_id}")
        return
    write_json_atomic(path, record)


def verify_reuse_sources(index: EvidenceIndex, records_root: Path) -> None:
    """逐条验证复用来源链最终落到已验证的新运行。

    每一代必须保持相同动作和动作身份；缺文件、环、未验证状态或非零新运行都会阻塞。
    """
    root = Path(records_root)
    for current in index.records.values():
        if current.status not in {EvidenceStatus.REUSED_EXACT, EvidenceStatus.REUSED_UNAFFECTED}:
            continue
        source_id = current.source_evidence_id
        seen = {current.evidence_id}
        while source_id:
            if source_id in seen:
                raise FinalizationError(f"复用来源链存在环: {source_id}")
            seen.add(source_id)
            path = root / f"{source_id}.json"
            if not path.is_file():
                raise FinalizationError(f"复用来源记录不存在: {source_id}")
            try:
                source = _record_from_json(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise FinalizationError(f"复用来源记录无效: {source_id}") from exc
            if source.evidence_id != source_id:
                raise FinalizationError(f"复用来源 ID 不一致: {source_id}")
            if source.action_id != current.action_id or source.identity_id != current.identity_id:
                raise FinalizationError(f"复用来源身份不一致: {source_id}")
            _validate_passing_record(source)
            if source.status == EvidenceStatus.NEW_RUN:
                break
            source_id = source.source_evidence_id
        else:
            raise FinalizationError(f"复用来源链未落到新运行: {current.evidence_id}")


def finalize_evidence(
    manifest: Any,
    selection: SelectionResult,
    index: EvidenceIndex,
    ledger: FailureLedger,
) -> FinalSummary:
    """校验所有必需证据并生成固定五维最终汇总。

    只有 ``new_run/reused_exact/reused_unaffected`` 可作为通过依据。缺记录、候选不一致、
    非零退出、未验证、复用无来源或开放失败均抛出 ``FinalizationError``。
    """
    task_id = str(getattr(manifest, "task_id", ""))
    if not task_id or index.task_id != task_id:
        raise FinalizationError("evidence-index task_id 与任务清单不一致")

    required = _required_actions(manifest, selection)
    incomplete: list[str] = []
    errors: list[str] = []
    valid_records: list[EvidenceRecord] = []
    for action_id in required:
        record = index.records.get(action_id)
        if record is None:
            incomplete.append(action_id)
            errors.append(f"{action_id}: missing")
            continue
        if record.action_id != action_id:
            incomplete.append(action_id)
            errors.append(f"{action_id}: record action mismatch")
            continue
        if record.candidate_id != index.candidate_id:
            incomplete.append(action_id)
            errors.append(f"{action_id}: candidate mismatch")
            continue
        try:
            _validate_passing_record(record)
        except FinalizationError as exc:
            incomplete.append(action_id)
            errors.append(str(exc))
            continue
        valid_records.append(record)

    open_failures = tuple(record.failure_id for record in ledger.records if record.superseded_by is None)
    if open_failures:
        errors.append(f"开放失败未闭合: {','.join(open_failures)}")
    if errors:
        raise FinalizationError("; ".join(errors))

    dimension_names = (
        "requirement_compliance",
        "code_quality",
        "actual_runtime",
        "source_buildability",
        "applicable_performance",
    )
    covered = {name: False for name in dimension_names}
    for record in valid_records:
        for dimension in _dimension_members(record.action_id):
            covered[dimension] = True
    dimensions = MappingProxyType(
        {name: "passed" if covered[name] else "not_applicable" for name in dimension_names}
    )
    return FinalSummary(
        task_id=task_id,
        candidate_id=index.candidate_id,
        passed=True,
        dimensions=dimensions,
        incomplete_actions=(),
    )


def write_evidence_documents(
    root: Path,
    *,
    manifest: Any,
    preflight: Any,
    selection: Any,
    evidence_index: EvidenceIndex,
    failure_ledger: FailureLedger,
    final_summary: FinalSummary,
) -> None:
    """原子写入六个固定顶层证据文件，供 CLI 和报告统一消费。"""
    directory = Path(root)
    documents = {
        "manifest": manifest,
        "preflight": preflight,
        "selection": selection,
        "evidence_index": evidence_index,
        "failure_ledger": failure_ledger,
        "final_summary": final_summary,
    }
    for key, value in documents.items():
        write_json_atomic(directory / _DOCUMENT_NAMES[key], value)


def require_denominator(expected: int, actual: int) -> None:
    """要求样本分母精确一致，漏样本不能以比例相近蒙混。"""
    if expected != actual:
        raise EvidenceGuardError(
            "sample_denominator_mismatch", f"样本分母不一致: expected={expected}, actual={actual}"
        )


def require_object(expected: str, actual: str) -> None:
    """要求权威结果属于预期业务对象。"""
    if expected != actual:
        raise EvidenceGuardError("wrong_object", f"业务对象错误: expected={expected}, actual={actual}")


def require_tool(expected: str, actual: str) -> None:
    """要求真实回执来自预期工具。"""
    if expected != actual:
        raise EvidenceGuardError("wrong_tool", f"工具错误: expected={expected}, actual={actual}")


def require_authorized(allowed: Sequence[str], actual: str) -> None:
    """要求实际工具在当前意图和确认允许集合中。"""
    if actual not in allowed:
        raise EvidenceGuardError("unauthorized", f"工具未授权: {actual}")


def require_unique_writes(write_ids: Sequence[str]) -> None:
    """要求业务写入回执唯一，重试或恢复不能重复产生副作用。"""
    if len(set(write_ids)) != len(write_ids):
        raise EvidenceGuardError("duplicate_write", "检测到重复业务写入")


def require_identity_match(expected: str, actual: str) -> None:
    """要求复用来源身份与当前动作身份一致。"""
    if expected != actual:
        raise EvidenceGuardError("identity_mismatch", "证据身份不匹配")


def require_test_body(entered_test_body: bool, exit_code: int) -> None:
    """要求预期失败确实进入测试体，命令或环境错误不能算红测成立。"""
    if not entered_test_body or exit_code != 0:
        raise EvidenceGuardError("command_error", "测试未正常进入并完成目标断言")
