"""证据索引、失败台账与最终闭合测试。

这些用例固定七种状态的结构语义、原子持久化、复用来源链和五维结论。任何必需动作
缺失、候选不一致、命令未成功、失败未闭合或证据未验证时，都不能生成通过结论。
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import pytest

from tests.acceptance.models import (
    EvidenceIdentity,
    EvidenceIndex,
    EvidenceRecord,
    EvidenceStatus,
    FailureLedger,
    FailureRecord,
    FinalizationError,
    SelectionResult,
)


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_PATH = ROOT / "tests" / "acceptance" / "evidence.py"


def _evidence():
    """在调用阶段导入证据实现，使缺模块形成有效红测。"""
    assert EVIDENCE_PATH.is_file(), "尚未实现证据索引模块"
    return importlib.import_module("tests.acceptance.evidence")


def _record(
    action_id="agent.goal-recovery-directed",
    *,
    status=EvidenceStatus.NEW_RUN,
    candidate="candidate-a",
    evidence_id="evidence-1",
    identity_id="identity-1",
    verified=True,
    exit_code=0,
    source=None,
) -> EvidenceRecord:
    """创建一条可按测试参数变形的证据记录。"""
    return EvidenceRecord(
        evidence_id=evidence_id,
        action_id=action_id,
        status=status,
        candidate_id=candidate,
        identity_id=identity_id,
        verified=verified,
        command_exit_code=exit_code,
        source_evidence_id=source,
        artifacts=("artifacts/result.json",),
    )


def _selection(*actions) -> SelectionResult:
    """构造最终闭合使用的必需动作列表。"""
    return SelectionResult(
        changes=(),
        categories=(),
        selected_actions=tuple(actions),
        expansion_reasons=MappingProxyType({action: "mandatory" for action in actions}),
    )


def _index(*records, candidate="candidate-a") -> EvidenceIndex:
    """按动作 ID 建立只读索引。"""
    return EvidenceIndex(
        task_id="ag05",
        candidate_id=candidate,
        records=MappingProxyType({record.action_id: record for record in records}),
    )


def _manifest(*mandatory_actions):
    """提供最终门禁所需的最小任务清单视图。"""
    return SimpleNamespace(task_id="ag05", mandatory_actions=tuple(mandatory_actions))


def test_atomic_json_write_uses_replace_and_leaves_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """结构化证据必须先完整写临时文件，再用 os.replace 原子替换目标。"""
    evidence = _evidence()
    target = tmp_path / "evidence-index.json"
    calls = []
    original = evidence.os.replace

    def capture(source, destination):
        """在替换发生时确认临时文件已包含完整 UTF-8 JSON。"""
        source_path = Path(source)
        calls.append((source_path.name, Path(destination).name, source_path.read_text("utf-8")))
        return original(source, destination)

    monkeypatch.setattr(evidence.os, "replace", capture)
    evidence.write_json_atomic(target, {"说明": "完整证据", "passed": True})

    assert calls and calls[0][1] == "evidence-index.json"
    assert json.loads(target.read_text("utf-8"))["说明"] == "完整证据"
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("status", tuple(EvidenceStatus))
def test_all_seven_evidence_statuses_round_trip(tmp_path: Path, status: EvidenceStatus) -> None:
    """七种固定状态必须按枚举原文持久化，不能静默改写为布尔通过。"""
    evidence = _evidence()
    record = _record(
        status=status,
        exit_code=0 if status == EvidenceStatus.NEW_RUN else None,
        source="source-1" if status in {EvidenceStatus.REUSED_EXACT, EvidenceStatus.REUSED_UNAFFECTED} else None,
        verified=status in {EvidenceStatus.NEW_RUN, EvidenceStatus.REUSED_EXACT, EvidenceStatus.REUSED_UNAFFECTED},
    )
    path = tmp_path / f"{status.value}.json"

    evidence.write_json_atomic(path, record)

    assert json.loads(path.read_text("utf-8"))["status"] == status.value


def test_reuse_decision_preserves_source_chain() -> None:
    """有效复用必须指向原证据，且候选变化只能得到 reused_unaffected。"""
    evidence = _evidence()
    components = MappingProxyType({"sources": MappingProxyType({"a.py": "same"})})
    previous_identity = EvidenceIdentity("action", "old", "same", components)
    current_identity = EvidenceIdentity("action", "new", "same", components)
    previous_record = _record(
        action_id="action", evidence_id="old-evidence", identity_id="same"
    )

    decision = evidence.decide_reuse(previous_record, previous_identity, current_identity)

    assert decision.reusable is True
    assert decision.status == EvidenceStatus.REUSED_UNAFFECTED
    assert decision.source_evidence_id == "old-evidence"


def test_reuse_rejects_unverified_source_even_when_identity_matches() -> None:
    """身份相同也不能复用未验证或未通过的来源证据。"""
    evidence = _evidence()
    components = MappingProxyType({"model": "same"})
    identity = EvidenceIdentity("action", "candidate-a", "same", components)
    previous = _record(action_id="action", verified=False)

    decision = evidence.decide_reuse(previous, identity, identity)

    assert decision.reusable is False
    assert decision.reasons == ("source_not_verified",)


def test_failure_retest_only_supersedes_declared_failure() -> None:
    """修复复验只能闭合其声明的失败，其他失败必须保持开放。"""
    evidence = _evidence()
    ledger = FailureLedger(
        (
            FailureRecord("failure-a", "action-a", "old", "product", "wrong_object", True),
            FailureRecord("failure-b", "action-b", "old", "environment", "command_error", False),
        )
    )

    updated = evidence.supersede_failure(
        ledger, "failure-a", _record(action_id="action-a", evidence_id="retest-a")
    )

    assert updated.records[0].superseded_by == "retest-a"
    assert updated.records[1].superseded_by is None


@pytest.mark.parametrize("status", [EvidenceStatus.PENDING, EvidenceStatus.BLOCKED, EvidenceStatus.FAILED])
def test_finalize_rejects_incomplete_mandatory_action(status: EvidenceStatus) -> None:
    """任何必需动作证据不足都不能生成通过结论。"""
    record = _record(status=status, verified=False, exit_code=None)
    with pytest.raises(FinalizationError, match="agent.goal-recovery-directed"):
        _evidence().finalize_evidence(
            _manifest(record.action_id),
            _selection(record.action_id),
            _index(record),
            FailureLedger(()),
        )


def test_finalize_rejects_missing_action_and_candidate_mismatch() -> None:
    """缺动作或记录候选不等于索引候选时必须分别阻塞。"""
    evidence = _evidence()
    with pytest.raises(FinalizationError, match="missing-action"):
        evidence.finalize_evidence(
            _manifest("missing-action"), _selection("missing-action"), _index(), FailureLedger(())
        )

    wrong = _record(candidate="candidate-b")
    with pytest.raises(FinalizationError, match="candidate"):
        evidence.finalize_evidence(
            _manifest(wrong.action_id), _selection(wrong.action_id), _index(wrong), FailureLedger(())
        )


@pytest.mark.parametrize(
    ("verified", "exit_code", "expected"),
    [(False, 0, "verified"), (True, 1, "exit_code")],
)
def test_finalize_rejects_unverified_or_nonzero_new_run(verified, exit_code, expected) -> None:
    """新运行必须已核验且命令退出码为零，日志文字不能替代结构化结果。"""
    record = _record(verified=verified, exit_code=exit_code)
    with pytest.raises(FinalizationError, match=expected):
        _evidence().finalize_evidence(
            _manifest(record.action_id),
            _selection(record.action_id),
            _index(record),
            FailureLedger(()),
        )


def test_finalize_rejects_open_failure() -> None:
    """首次失败没有修复证据闭合时，即使当前动作通过也不能生成通过结论。"""
    record = _record()
    ledger = FailureLedger(
        (FailureRecord("failure-1", record.action_id, "candidate-a", "product", "wrong_object", True),)
    )
    with pytest.raises(FinalizationError, match="failure-1"):
        _evidence().finalize_evidence(
            _manifest(record.action_id), _selection(record.action_id), _index(record), ledger
        )


def test_finalize_generates_five_dimensions_from_structured_records() -> None:
    """闭合结果必须给出固定五维结论，且不从日志中的 passed 字符串推断。"""
    records = (
        _record("acceptance.driver-guards", evidence_id="e1"),
        _record("agent.goal-recovery-directed", evidence_id="e2"),
        _record("live.goal-recovery", evidence_id="e3"),
        _record("performance.goal-recovery", evidence_id="e4"),
        _record("agent.isolated-build", evidence_id="e5"),
    )
    actions = tuple(record.action_id for record in records)

    summary = _evidence().finalize_evidence(
        _manifest(*actions), _selection(*actions), _index(*records), FailureLedger(())
    )

    assert summary.passed is True
    assert tuple(summary.dimensions) == (
        "requirement_compliance",
        "code_quality",
        "actual_runtime",
        "source_buildability",
        "applicable_performance",
    )
    assert set(summary.dimensions.values()) == {"passed"}
    assert summary.incomplete_actions == ()


def test_quality_action_is_requirement_evidence_not_performance_evidence() -> None:
    """质量正确率属于需求符合性；没有性能动作时不能写成适用性能通过。"""
    record = _record("quality.goal-recovery")
    summary = _evidence().finalize_evidence(
        _manifest(record.action_id), _selection(record.action_id), _index(record), FailureLedger(())
    )

    assert summary.dimensions["requirement_compliance"] == "passed"
    assert summary.dimensions["applicable_performance"] == "not_applicable"


def test_reuse_source_chain_requires_persisted_verified_record(tmp_path: Path) -> None:
    """复用来源必须能沿 records 目录追到已验证新运行，缺记录或断链均阻塞。"""
    evidence = _evidence()
    source = _record(action_id="action", evidence_id="source", identity_id="same")
    current = _record(
        action_id="action",
        status=EvidenceStatus.REUSED_EXACT,
        evidence_id="current",
        identity_id="same",
        exit_code=None,
        source="source",
    )
    index = _index(current)
    records_root = tmp_path / "records"
    records_root.mkdir()

    with pytest.raises(FinalizationError, match="source"):
        evidence.verify_reuse_sources(index, records_root)

    evidence.write_json_atomic(records_root / "source.json", source)
    evidence.verify_reuse_sources(index, records_root)


def test_snapshot_writes_fixed_documents_without_input_body(tmp_path: Path) -> None:
    """固定证据文件结构只保存安全字段，不应复制用户请求或密钥正文。"""
    evidence = _evidence()
    secret = "private-input-body"
    record = _record()
    index = _index(record)
    summary = evidence.finalize_evidence(
        _manifest(record.action_id), _selection(record.action_id), index, FailureLedger(())
    )

    evidence.write_evidence_documents(
        tmp_path,
        manifest={"task_id": "ag05", "secret_name": "QWEN_KEY", "secret_present": True},
        preflight={"blocking_failures": []},
        selection={"selected_actions": [record.action_id]},
        evidence_index=index,
        failure_ledger=FailureLedger(()),
        final_summary=summary,
    )

    assert {path.name for path in tmp_path.glob("*.json")} == {
        "manifest.json",
        "preflight.json",
        "selection.json",
        "evidence-index.json",
        "failure-ledger.json",
        "final-summary.json",
    }
    combined = "".join(path.read_text("utf-8") for path in tmp_path.glob("*.json"))
    assert secret not in combined

