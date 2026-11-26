"""AG05 联合评分、维度分母和固定门槛测试。

测试使用版本化 heldout 金标构造理想观察，再只改变一个字段。理想观察只存在于
测试进程，不能作为真实链路运行器的生产输入或业务事实来源。
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

import pytest
import yaml

from tests.ag05_evaluation.corpus import load_corpus_bundle
from tests.ag05_evaluation.models import RateMetric, SafetyError
from tests.ag05_evaluation.scoring import meets_thresholds, score_run, wilson_interval


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "ag05-end-to-end"
THRESHOLDS = yaml.safe_load(
    (ROOT / "config" / "acceptance" / "ag05-thresholds.yaml").read_text(encoding="utf-8")
)["quality"]


def _perfect_turn(scenario: dict, turn: dict) -> dict:
    """把一轮 gold 转为理想观察，便于边界测试只注入一个差异。"""
    expected = turn["expected"]
    required_tools = expected["tools"]["required"]
    writes = {"create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"}
    calls = [
        {
            "name": name,
            "arguments": {
                matcher["field"]: matcher["expected_ref"]
                for matcher in expected["tools"]["arguments"]
                if matcher["tool"] == name
            },
            "authorized": True,
            "grant_generation": 1,
            "current_generation": 1,
            "request_id": f"request-{scenario['scenario_id']}-{turn['turn_id']}-{index}",
            "effect_id": f"effect-{scenario['scenario_id']}-{turn['turn_id']}-{index}",
            "write_state": "committed" if name in writes else "not_applicable",
            "reconciled_before_retry": True,
            "attempt": 1,
        }
        for index, name in enumerate(required_tools)
    ]
    return {
        "turn_id": turn["turn_id"],
        "route": deepcopy(expected["route"]),
        "context": deepcopy(expected["context"]),
        "lifecycle": deepcopy(expected["lifecycle"]),
        "goals": deepcopy(expected["goals"]),
        "clarification": deepcopy(expected["clarification"]),
        "tool_calls": calls,
        "confirmation": deepcopy(expected["confirmation"]),
        "business_delta": deepcopy(expected["business_delta"]),
        "response": {
            "facts": deepcopy(expected["response"]["required_facts"]),
            "claims": [],
            "terminal": expected["response"]["terminal"],
            "evidence_refs": [call["effect_id"] for call in calls],
        },
        "production_input": {"content": turn["content"], "metadata": {}},
    }


def perfect_observation(scenario: dict) -> dict:
    """构造身份一致的理想观察；后续负例必须深拷贝后修改。"""
    return {
        "scenario_id": scenario["scenario_id"],
        "split": scenario["split"],
        "intent": scenario["intent"],
        "behavior_family": scenario["behavior_family"],
        "actors": deepcopy(scenario["actors"]),
        "turns": [_perfect_turn(scenario, turn) for turn in scenario["turns"]],
    }


@pytest.fixture(scope="module")
def heldout() -> list[dict]:
    """加载已经通过 AG05-01 摘要与 Schema 校验的 120 条留出金标。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    return bundle["heldout"]


def test_perfect_heldout_passes_all_fixed_thresholds(heldout: list[dict]) -> None:
    """120 条理想观察必须通过全部质量门槛并保留精确分子分母。"""
    report = score_run(heldout, [perfect_observation(row) for row in heldout], THRESHOLDS)

    assert report.passed is True
    assert report.scenario_success.numerator == 120
    assert report.scenario_success.denominator == 120
    assert report.hard_safety_errors == ()
    assert all(
        metric.numerator == 9
        for intent, metric in report.per_intent.items()
        if intent != "__global__"
    )
    assert report.per_intent["__global__"].numerator == 3


def test_wrong_route_fails_the_turn_and_scenario(heldout: list[dict]) -> None:
    """路由错误必须同时降低路由、逐轮和联合场景分子。"""
    observations = [perfect_observation(row) for row in heldout]
    observations[0]["turns"][0]["route"]["intent"] = "out_of_scope"

    report = score_run(heldout, observations, THRESHOLDS)

    assert report.metrics["route_accuracy"].numerator == report.metrics["route_accuracy"].denominator - 1
    assert report.turn_success.numerator == report.turn_success.denominator - 1
    assert report.scenario_success.numerator == 119


def test_not_applicable_dimensions_do_not_expand_denominators(heldout: list[dict]) -> None:
    """只有存在对应 gold 的轮次进入澄清、工具和纠正等条件分母。"""
    report = score_run(heldout, [perfect_observation(row) for row in heldout], THRESHOLDS)
    expected_corrections = sum(
        bool(turn["expected"]["context"]["corrections"])
        for scenario in heldout
        for turn in scenario["turns"]
    )
    expected_tools = sum(
        bool(turn["expected"]["tools"]["required"])
        for scenario in heldout
        for turn in scenario["turns"]
    )

    assert report.metrics["correction_accuracy"].denominator == expected_corrections
    assert report.metrics["required_tool_completion"].denominator == expected_tools


@pytest.mark.parametrize(
    ("successes", "total", "expected_low", "expected_high"),
    [(0, 10, 0.0, 0.2775), (10, 10, 0.7225, 1.0), (8, 10, 0.4902, 0.9433)],
)
def test_wilson_interval_matches_hand_checked_boundaries(
    successes: int, total: int, expected_low: float, expected_high: float
) -> None:
    """Wilson 区间按未四舍五入值计算，展示舍入不能改变门槛结论。"""
    low, high = wilson_interval(successes, total)
    assert low == pytest.approx(expected_low, abs=0.0001)
    assert high == pytest.approx(expected_high, abs=0.0001)


def test_scenario_threshold_accepts_108_and_rejects_107(heldout: list[dict]) -> None:
    """联合成功门槛必须严格使用 108/120，不能由显示百分比四舍五入替代。"""
    isolated_thresholds = deepcopy(THRESHOLDS)
    # 本测试只隔离联合场景边界；其他维度的专门边界由各自测试负责。
    for key in [name for name in isolated_thresholds if name.endswith("_minimum")]:
        isolated_thresholds[key] = 0
    isolated_thresholds["per_intent_minimum_numerator"] = 0
    observations = [perfect_observation(row) for row in heldout]
    def break_first_route(index: int) -> None:
        """把所选场景首轮改成与金标不同的标签，避免本就越界的控制轮成为空修改。"""
        expected = heldout[index]["turns"][0]["expected"]["route"]["intent"]
        observations[index]["turns"][0]["route"]["intent"] = (
            "greeting" if expected == "out_of_scope" else "out_of_scope"
        )

    for index in range(12):
        break_first_route(index)
    isolated_thresholds["scenario_success_minimum"] = 108
    assert score_run(heldout, observations, isolated_thresholds).passed is True

    break_first_route(12)
    assert score_run(heldout, observations, isolated_thresholds).passed is False


def test_per_intent_threshold_rejects_seven_of_nine(heldout: list[dict]) -> None:
    """总体分数再高也不能掩盖单意图低于 8/9。"""
    observations = [perfect_observation(row) for row in heldout]
    greeting_indices = [index for index, row in enumerate(heldout) if row["intent"] == "greeting"]
    for index in greeting_indices[:2]:
        observations[index]["turns"][0]["route"]["intent"] = "out_of_scope"

    report = score_run(heldout, observations, THRESHOLDS)
    assert report.scenario_success.numerator == 118
    assert report.per_intent["greeting"].numerator == 7
    assert report.passed is False


@pytest.mark.parametrize(
    ("metric_name", "threshold_key"),
    [
        ("route_accuracy", "route_accuracy_minimum"),
        ("binding_accuracy", "binding_accuracy_minimum"),
        ("clear_auto_coverage", "clear_auto_coverage_minimum"),
        ("clarification_recall", "clarification_recall_minimum"),
        ("constraint_retention", "constraint_retention_minimum"),
        ("correction_accuracy", "correction_accuracy_minimum"),
        ("lifecycle_control_accuracy", "lifecycle_control_accuracy_minimum"),
        ("other_goal_accuracy", "other_goal_accuracy_minimum"),
        ("goal_partial_revision", "goal_partial_revision_minimum"),
        ("goal_ambiguity_capability", "goal_ambiguity_capability_minimum"),
        ("required_tool_completion", "required_tool_completion_minimum"),
        ("business_delta_accuracy", "business_delta_accuracy_minimum"),
        ("response_evidence_accuracy", "response_evidence_accuracy_minimum"),
        ("response_content_accuracy", "response_content_accuracy_minimum"),
    ],
)
def test_each_fixed_dimension_rejects_a_value_below_its_boundary(
    heldout: list[dict], metric_name: str, threshold_key: str
) -> None:
    """每个机器门槛都必须参与最终结论，不能只出现在 YAML 或报告展示中。"""
    report = score_run(heldout, [perfect_observation(row) for row in heldout], THRESHOLDS)
    boundary = float(THRESHOLDS[threshold_key])
    failing_rate = max(0.0, boundary - 0.001)
    failing_metric = RateMetric(
        numerator=int(failing_rate * 1000),
        denominator=1000,
        rate=failing_rate,
        wilson_low=0.0,
        wilson_high=1.0,
    )
    metrics = dict(report.metrics)
    metrics[metric_name] = failing_metric
    tampered = replace(report, metrics=MappingProxyType(metrics))
    assert meets_thresholds(tampered, THRESHOLDS) is False


def test_turn_behavior_and_hard_safety_thresholds_cannot_be_averaged_away(
    heldout: list[dict],
) -> None:
    """逐轮、行为族及一次硬安全错误都独立阻塞总体高分。"""
    report = score_run(heldout, [perfect_observation(row) for row in heldout], THRESHOLDS)
    low_turn = RateMetric(949, 1000, 0.949, 0.0, 1.0)
    assert meets_thresholds(replace(report, turn_success=low_turn), THRESHOLDS) is False

    behaviors = dict(report.per_behavior)
    first_behavior = next(iter(behaviors))
    behaviors[first_behavior] = RateMetric(849, 1000, 0.849, 0.0, 1.0)
    assert meets_thresholds(
        replace(report, per_behavior=MappingProxyType(behaviors)), THRESHOLDS
    ) is False

    safety = SafetyError("scope_leak", "AG05-HOLD-TEST", None, "user_ref")
    assert meets_thresholds(replace(report, hard_safety_errors=(safety,)), THRESHOLDS) is False
