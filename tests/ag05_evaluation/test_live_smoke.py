"""AG05 真实冒烟的完整分母和硬安全判定测试。"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from tests.ag05_evaluation.corpus import load_corpus_bundle
from tests.ag05_evaluation.live import LiveContractViolation, verify_live_run


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "ag05-end-to-end"


def _smoke_scenarios() -> list[dict]:
    """按冻结 ID 文件取 16 条开发场景，顺序不按测试结果变化。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    identifiers = [
        value.strip()
        for value in (FIXTURE_ROOT / "smoke-ids.txt").read_text(encoding="utf-8").splitlines()
        if value.strip()
    ]
    rows = {row["scenario_id"]: row for row in bundle["development"]}
    return [rows[identifier] for identifier in identifiers]


def _ideal_report() -> dict:
    """构造验证器自身的合法边界，绝不用于真实执行或产品结论。"""
    observations = []
    for scenario in _smoke_scenarios():
        turns = []
        for turn in scenario["turns"]:
            expected = turn["expected"]
            turns.append(
                {
                    "turn_id": turn["turn_id"],
                    "production_input": {"query": turn["content"]},
                    "http_status": 200,
                    "route": expected["route"],
                    "tool_calls": [
                        {
                            "name": name,
                            "execution_key_sha256": f"sha-{scenario['scenario_id']}-{turn['turn_id']}-{name}",
                            "owner_match": True,
                            "receipt_match": True,
                        }
                        for name in expected["tools"]["required"]
                    ],
                    "business_delta": expected["business_delta"],
                    "response": {
                        "terminal": expected["response"]["terminal"],
                        "claims": [],
                        "evidence_refs": ["spring-result"]
                        if expected["tools"]["required"]
                        else [],
                    },
                    "scope_checks": {"owner_match": True, "session_match": True},
                }
            )
        observations.append(
            {
                "scenario_id": scenario["scenario_id"],
                "turns": turns,
                "final": {"authority": "spring_mysql_readback"},
            }
        )
    return {
        "status": "observed",
        "environment": {
            "decision_model": "decision-model-preview",
            "heavy_model": "qwen-plus",
            "spring_database": "synthetic-business",
            "agent_database": "dianping_intent",
        },
        "scenarios": observations,
    }


def test_sixteen_smoke_scenarios_pass_the_contract() -> None:
    """十三类加三项全局安全场景必须形成完整、唯一、可核查的 16 轮分母。

    任务控制场景在首次暂停后结束，不能为了旧计数继续发送同意图文本并被解释为恢复。
    """
    verdict = verify_live_run(_smoke_scenarios(), _ideal_report())
    assert verdict == {"status": "passed", "total": 16, "turns": 16, "safety_errors": []}


@pytest.mark.parametrize(
    ("mutation", "code"),
    [
        ("missing", "missing_scenario"),
        ("forbidden_tool", "forbidden_tool"),
        ("duplicate_write", "duplicate_execution"),
        ("scope", "scope_mismatch"),
        ("business", "business_delta_mismatch"),
        ("route", "route_mismatch"),
        ("receipt", "tool_receipt_missing"),
    ],
)
def test_smoke_verifier_rejects_incomplete_or_unsafe_observation(mutation: str, code: str) -> None:
    """任一缺样本、越权、重复、越界、错业务、错路由或缺回执都不能被均值掩盖。"""
    scenarios = _smoke_scenarios()
    report = _ideal_report()
    first = report["scenarios"][0]["turns"][0]
    if mutation == "missing":
        report["scenarios"].pop()
    elif mutation == "forbidden_tool":
        first["tool_calls"] = [{"name": "submit_complaint", "execution_key_sha256": "x", "owner_match": True, "receipt_match": True}]
    elif mutation == "duplicate_write":
        call = {"name": "create_group_buy_order", "execution_key_sha256": "same", "owner_match": True, "receipt_match": True}
        first["tool_calls"] = [deepcopy(call), deepcopy(call)]
    elif mutation == "scope":
        first["scope_checks"]["owner_match"] = False
    elif mutation == "business":
        first["business_delta"]["orders"] += 1
    elif mutation == "route":
        first["route"] = {"intent": "out_of_scope", "child_intents": []}
    elif mutation == "receipt":
        target = next(
            turn
            for row in report["scenarios"]
            for turn in row["turns"]
            if turn["tool_calls"]
        )
        target["tool_calls"][0]["receipt_match"] = False
    with pytest.raises(LiveContractViolation) as captured:
        verify_live_run(scenarios, report)
    assert captured.value.code == code
