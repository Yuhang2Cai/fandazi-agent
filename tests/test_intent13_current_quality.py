"""当前稳定候选的 intent13 120 条分层回归评分测试。"""

from __future__ import annotations

import os

import pytest

from tests.intent13_current_quality import load_model_environment, require_audit_success, score_current_batch


def _cases() -> list[dict]:
    """构造与正式 80 单目标、30 复合、10 边界相同的固定分层。"""
    cases: list[dict] = []
    for index in range(80):
        cases.append({"caseId": f"S-{index}", "group": "single", "expected": "faq"})
    for index in range(30):
        cases.append({"caseId": f"C-{index}", "group": "composite", "expected": "composite"})
    for index in range(10):
        cases.append({"caseId": f"B-{index}", "group": "boundary", "expected": "faq"})
    return cases


def _observations(cases: list[dict]) -> list[dict]:
    """生成全部正确且在线审计成功的观测，便于单独改变一个门槛。"""
    return [
        {
            "caseId": case["caseId"],
            "predicted": case["expected"],
            "errorType": None,
            "auditError": False,
        }
        for case in cases
    ]


def test_current_batch_uses_frozen_batch_one_comparison_gate() -> None:
    """120 条当前候选须不低于冻结 A 第一批，并且十条边界全部正确。"""
    cases = _cases()
    metrics = score_current_batch(
        cases,
        _observations(cases),
        baseline={"correct": 113, "singleCorrect": 76},
    )

    assert metrics["total"] == 120
    assert metrics["correct"] == 120
    assert metrics["gates"] == {
        "complete": True,
        "overall_not_below_baseline": True,
        "single_not_below_baseline": True,
        "boundary_all_correct": True,
        "no_execution_errors": True,
        "audit_complete": True,
    }
    assert metrics["passed"] is True


def test_known_refund_or_any_boundary_error_fails_without_relabeling() -> None:
    """固定边界错一条即失败，评分器不能删除样本或把标签改成模型输出。"""
    cases = _cases()
    observations = _observations(cases)
    observations[-1]["predicted"] = "out_of_scope"

    metrics = score_current_batch(
        cases,
        observations,
        baseline={"correct": 113, "singleCorrect": 76},
    )

    assert metrics["boundaryCorrect"] == 9
    assert metrics["failures"] == ["B-9"]
    assert metrics["gates"]["boundary_all_correct"] is False
    assert metrics["passed"] is False


def test_online_batch_stops_immediately_when_audit_is_missing() -> None:
    """审计写入失败后必须停止昂贵批次，不能继续消耗模型再把整批记失败。"""
    with pytest.raises(RuntimeError, match="审计写入失败"):
        require_audit_success({"caseId": "IR13R2-001", "auditError": True})


def test_model_env_does_not_replace_selected_acceptance_database(tmp_path, monkeypatch) -> None:
    """共享模型 env 中的历史 DB_URL 不能覆盖本轮已选择的隔离验收数据库。"""
    model_env = tmp_path / ".env"
    model_env.write_text("DB_URL=mysql://localhost:3306/old\nQWEN_KEY=current-key\n", encoding="utf-8")
    monkeypatch.setenv("DB_URL", "mysql://127.0.0.1:13326/dianping_intent")
    monkeypatch.delenv("QWEN_KEY", raising=False)

    load_model_environment(model_env)

    assert os.environ["DB_URL"] == "mysql://127.0.0.1:13326/dianping_intent"
    assert os.environ["QWEN_KEY"] == "current-key"
