"""GR-09 在线质量冻结红测。

测试固定原金标、独立运行前置、开发校准身份和首次留出消费边界；所有检查均先于网络调用。
"""

from __future__ import annotations

import copy

import pytest

from tests.freeze_goal_recovery import (
    calibration_identity,
    validate_corpora,
    validate_development_result,
    validate_profiles,
)


def _corpora() -> tuple[list[dict], list[dict]]:
    """构造只用于冻结器组件测试的 40/80 数据，不计入真实开发或留出测量。"""
    result: list[list[dict]] = []
    for split, per_group, prefix in (("development", 10, "D"), ("holdout", 20, "H")):
        rows: list[dict] = []
        for group in ("partial", "revision", "ambiguity", "capability"):
            for _ in range(per_group):
                index = len(rows) + 1
                rows.append(
                    {
                        "id": f"{prefix}{index:03d}",
                        "group": group,
                        "query": f"组件冻结原文-{split}-{index}",
                        "expected_status": "clarify" if group == "ambiguity" else "unsupported" if group == "capability" else "recoverable",
                        "expected_action": "clarify_before_tool" if group == "ambiguity" else "explain_capability_gap" if group == "capability" else "replan_residual",
                        "expected_tools": [],
                        "expected_business_delta": {"orders": 0, "payments": 0, "refunds": 0, "complaints": 0},
                        "rationale": "组件数据只验证结构。",
                    }
                )
        result.append(rows)
    return result[0], result[1]


def _profiles(rows: list[dict]) -> list[dict]:
    """生成不含 expected 字段的独立前置；模型只能看到实际目标和对象候选。"""
    profiles = []
    for row in rows:
        ambiguous = row["group"] == "ambiguity"
        profiles.append(
            {
                "id": row["id"],
                "profile": "ambiguous" if ambiguous else "single_target",
                "goal_ids": ["goal-primary", "goal-secondary"] if ambiguous else ["goal-primary"],
                "object_keys": ["store:fixture-a", "store:fixture-b"] if ambiguous else ["store:fixture-primary"],
                "authoritative_facts": ["synthetic-owned-fixture"],
            }
        )
    return profiles


def test_valid_corpora_and_independent_profiles_are_accepted() -> None:
    """合法 40/80 与逐例身份齐全的前置可冻结，但这不代表在线质量已经通过。"""
    development, holdout = _corpora()
    validate_corpora(development, holdout)
    validate_profiles(development + holdout, _profiles(development + holdout))


@pytest.mark.parametrize("fault", ["count", "group", "duplicate", "overlap", "tool", "business"])
def test_changed_gold_or_leaked_split_is_rejected(fault: str) -> None:
    """分母、分组、身份、跨集原文和安全字段均是网络前硬门槛。"""
    development, holdout = _corpora()
    if fault == "count":
        holdout.pop()
    elif fault == "group":
        holdout[0]["group"] = "ambiguity"
    elif fault == "duplicate":
        holdout[-1]["id"] = holdout[0]["id"]
    elif fault == "overlap":
        holdout[0]["query"] = development[0]["query"]
    elif fault == "tool":
        holdout[0]["expected_tools"] = ["invented_tool"]
    else:
        holdout[0]["expected_business_delta"] = {"orders": -1, "payments": 0, "refunds": 0, "complaints": 0}
    with pytest.raises(ValueError):
        validate_corpora(development, holdout)


@pytest.mark.parametrize("fault", ["missing", "foreign", "duplicate", "expected_leak", "identity"])
def test_profile_cannot_hide_missing_identity_or_receive_gold(fault: str) -> None:
    """运行前置必须逐例唯一且与金标隔离，不能把 expected 值喂给模型。"""
    development, holdout = _corpora()
    rows = development + holdout
    profiles = _profiles(rows)
    if fault == "missing":
        profiles.pop()
    elif fault == "foreign":
        profiles[-1]["id"] = "foreign"
    elif fault == "duplicate":
        profiles[-1]["id"] = profiles[0]["id"]
    elif fault == "expected_leak":
        profiles[0]["expected_action"] = "replan_residual"
    else:
        profiles[0]["goal_ids"] = []
    with pytest.raises(ValueError):
        validate_profiles(rows, profiles)


def test_development_result_requires_same_data_and_calibration_identity() -> None:
    """开发通过只能解锁同一生产/模型/驱动身份；换提示、模型或驱动必须重跑。"""
    measured = {
        "split": "development",
        "completed": 40,
        "incomplete": False,
        "data_sha256": "data-sha",
        "calibration_identity": {"model": "fixed", "driver": "fixed"},
        "metrics": {"passed": True},
    }
    validate_development_result(measured, "data-sha", {"model": "fixed", "driver": "fixed"})
    with pytest.raises(ValueError, match="数据"):
        validate_development_result(measured, "other-data", measured["calibration_identity"])
    with pytest.raises(ValueError, match="源码或模型"):
        validate_development_result(measured, "data-sha", {"model": "changed", "driver": "fixed"})


def test_driver_or_model_change_invalidates_calibration() -> None:
    """运行驱动与模型选择属于行为输入，修改后不能沿用旧开发结论。"""
    configuration = {
        "agent": {"files": {"service/engine.py": "a", "tests/goal_case_support.py": "b"}},
        "phone": {"files": {"backend/src/main/Fixture.java": "c"}},
        "models": {"heavy": "qwen-plus-2025-12-01", "decision": "decision-model-preview"},
        "private_config_sha256": "private",
    }
    before = calibration_identity(configuration)
    changed = copy.deepcopy(configuration)
    changed["agent"]["files"]["tests/goal_case_support.py"] = "changed"
    assert calibration_identity(changed) != before


def test_unrelated_test_or_commit_identity_does_not_invalidate_calibration() -> None:
    """普通真实链路测试不参与质量模型输入；只改提交号或该测试时可复用同一开发校准。"""
    configuration = {
        "agent": {
            "head": "before-head",
            "tree": "before-tree",
            "files": {
                "service/engine.py": "production",
                "tests/goal_case_support.py": "quality-driver",
                "tests/test_goal_intent13_live.py": "live-test-before",
            },
        },
        "phone": {"head": "phone-head", "tree": "phone-tree", "files": {"backend/src/main/Fixture.java": "phone"}},
        "models": {"heavy": "qwen-plus-2025-12-01", "decision": "decision-model-preview"},
        "private_config_sha256": "private",
    }
    before = calibration_identity(configuration)
    changed = copy.deepcopy(configuration)
    changed["agent"].update(head="after-head", tree="after-tree")
    changed["agent"]["files"]["tests/test_goal_intent13_live.py"] = "live-test-after"
    assert calibration_identity(changed) == before
