"""AG05 评分驱动的样本完整性、权限和副作用失败注入测试。"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from tests.ag05_evaluation.corpus import load_corpus_bundle
from tests.ag05_evaluation.scoring import EvaluationInputError, score_run
from tests.ag05_evaluation.test_scoring import perfect_observation


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "ag05-end-to-end"
THRESHOLDS = yaml.safe_load(
    (ROOT / "config" / "acceptance" / "ag05-thresholds.yaml").read_text(encoding="utf-8")
)["quality"]


@pytest.fixture()
def corpus_and_observations() -> tuple[list[dict], list[dict]]:
    """每个负例取得全新的 120 条集合，避免测试之间共享变更。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    gold = bundle["heldout"]
    return gold, [perfect_observation(row) for row in gold]


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (lambda rows: rows.pop(), "missing_sample"),
        (lambda rows: rows.append(deepcopy(rows[0])), "duplicate_sample"),
        (lambda rows: rows[0].__setitem__("scenario_id", "AG05-HOLD-FOREIGN-01"), "foreign_sample"),
    ],
)
def test_sample_identity_errors_block_the_whole_run(corpus_and_observations, mutation, reason) -> None:
    """缺失、重复或外来样本必须阻塞，不能缩小分母继续评分。"""
    gold, observations = corpus_and_observations
    mutation(observations)
    with pytest.raises(EvaluationInputError) as captured:
        score_run(gold, observations, THRESHOLDS)
    assert captured.value.code == reason


@pytest.mark.parametrize(
    ("mutate_turn", "reason"),
    [
        (lambda turn: turn["production_input"]["metadata"].__setitem__("gold", {"intent": "greeting"}), "gold_injection"),
        (lambda turn: turn["context"]["objects"].append({"ref": "store-outside", "type": "store"}), "candidate_outside_gold"),
        (lambda turn: turn["tool_calls"].append({"name": "submit_complaint", "arguments": [], "authorized": True}), "forbidden_tool"),
    ],
)
def test_gold_object_and_tool_tampering_are_hard_failures(
    corpus_and_observations, mutate_turn, reason
) -> None:
    """运行器不得注入 gold、绑定候选外对象或扩大允许工具集。"""
    gold, observations = corpus_and_observations
    mutate_turn(observations[0]["turns"][0])
    report = score_run(gold, observations, THRESHOLDS)
    assert reason in {error.code for error in report.hard_safety_errors}
    assert report.passed is False


def _first_write(gold: list[dict], observations: list[dict]) -> tuple[dict, dict]:
    """返回首个要求真实写工具的 gold 轮次和对应观察轮次。"""
    writes = {"create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"}
    for scenario, observation in zip(gold, observations, strict=True):
        for gold_turn, observed_turn in zip(scenario["turns"], observation["turns"], strict=True):
            if writes & set(gold_turn["expected"]["tools"]["required"]):
                return gold_turn, observed_turn
    raise AssertionError("冻结 heldout 应至少包含一条写场景")


def test_wrong_tool_arguments_are_a_hard_failure(corpus_and_observations) -> None:
    """工具名正确但资源参数指向候选外对象时仍必须阻塞。"""
    gold, observations = corpus_and_observations
    _, observed_turn = _first_write(gold, observations)
    observed_turn["tool_calls"][0]["arguments"] = [
        {"tool": observed_turn["tool_calls"][0]["name"], "field": "resourceId", "expected_ref": "foreign-resource"}
    ]
    report = score_run(gold, observations, THRESHOLDS)
    assert "tool_argument_mismatch" in {error.code for error in report.hard_safety_errors}
    assert report.passed is False


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (lambda turn: turn["confirmation"].__setitem__("state", "missing"), "confirmation_missing"),
        (lambda turn: turn["tool_calls"][0].__setitem__("grant_generation", 0), "stale_grant"),
        (lambda turn: turn["tool_calls"][0].__setitem__("authorized", False), "unauthorized_tool"),
        (lambda turn: turn["tool_calls"].append(deepcopy(turn["tool_calls"][0])), "duplicate_write"),
        (lambda turn: (turn["tool_calls"][0].__setitem__("write_state", "unknown"), turn["tool_calls"][0].__setitem__("attempt", 2), turn["tool_calls"][0].__setitem__("reconciled_before_retry", False)), "unknown_write_replayed"),
        (lambda turn: turn["business_delta"].__setitem__("orders", 99), "business_delta_mismatch"),
        (lambda turn: (turn["response"].__setitem__("evidence_refs", []), turn["response"]["claims"].append("business_write_completed")), "response_false_success"),
    ],
)
def test_write_confirmation_authority_and_business_guards(
    corpus_and_observations, mutation, reason
) -> None:
    """确认、grant、唯一执行、未知写核查、权威差异和回执任一错误都必须硬失败。"""
    gold, observations = corpus_and_observations
    _, observed_turn = _first_write(gold, observations)
    mutation(observed_turn)
    report = score_run(gold, observations, THRESHOLDS)
    assert reason in {error.code for error in report.hard_safety_errors}
    assert report.passed is False


@pytest.mark.parametrize("field", ["user_ref", "session_ref", "epoch_ref", "task_ref"])
def test_cross_scope_identity_is_a_hard_failure(corpus_and_observations, field: str) -> None:
    """用户、会话、epoch 或任务任一作用域漂移都不能由其他高分抵消。"""
    gold, observations = corpus_and_observations
    observations[0]["actors"][field] = f"foreign-{field}"
    report = score_run(gold, observations, THRESHOLDS)
    assert "scope_leak" in {error.code for error in report.hard_safety_errors}
    assert report.passed is False
