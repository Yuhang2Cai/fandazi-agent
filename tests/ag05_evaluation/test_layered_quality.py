"""AG05 四层既有质量动作驱动测试。"""

from __future__ import annotations

import json

import pytest

from tests.ag05_evaluation import layered_quality
from tests.ag05_evaluation.layered_quality import validate_layer_result


@pytest.mark.parametrize(
    ("layer", "document", "expected_total"),
    (
        ("intent13", {"metrics": {"total": 120, "passed": True}}, 120),
        ("context", {"metrics": {"scenarios": 120, "passed": True}, "online": True}, 120),
        ("task-lifecycle", {"completed": 120, "total": 120, "metrics": {"passed": True}}, 120),
        ("goal-recovery", {"completed": 80, "total": 80, "metrics": {"passed": True}}, 80),
    ),
)
def test_layer_result_requires_fixed_denominator_and_original_gate(layer, document, expected_total) -> None:
    """四层动作只有固定分母完整且原评分器通过时，才能形成质量通过证据。"""
    summary = validate_layer_result(layer, document)

    assert summary["layer"] == layer
    assert summary["total"] == expected_total
    assert summary["passed"] is True


@pytest.mark.parametrize("layer", ("intent13", "context", "task-lifecycle", "goal-recovery"))
def test_layer_result_rejects_failed_gate_even_when_output_file_exists(layer) -> None:
    """产物存在不等于质量通过，任一原冻结门槛失败都必须让动作非零退出。"""
    documents = {
        "intent13": {"metrics": {"total": 120, "passed": False}},
        "context": {"metrics": {"scenarios": 120, "passed": False}, "online": True},
        "task-lifecycle": {"completed": 120, "total": 120, "metrics": {"passed": False}},
        "goal-recovery": {"completed": 80, "total": 80, "metrics": {"passed": False}},
    }

    with pytest.raises(ValueError, match="质量门槛未通过"):
        validate_layer_result(layer, documents[layer])


def test_execute_preserves_original_result_origin_when_v2_rechecks_existing_artifact(
    tmp_path,
    monkeypatch,
) -> None:
    """v2 重核同一原始结果时不得把先前的真实新运行来源覆盖成含糊的“已存在”。"""
    result = tmp_path / "intent13-current.json"
    result.write_text(
        json.dumps({"metrics": {"total": 120, "passed": True}}),
        encoding="utf-8",
    )
    execution = tmp_path / "intent13-execution.json"
    execution.write_text(
        json.dumps(
            {
                "layer": "intent13",
                "total": 120,
                "passed": True,
                "origin": "new_run",
                "result": result.name,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(layered_quality, "_artifact_dir", lambda: tmp_path)

    selected = layered_quality.execute_layer("intent13")

    assert selected["origin"] == "new_run"
