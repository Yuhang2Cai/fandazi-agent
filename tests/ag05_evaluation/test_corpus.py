"""AG05 统一场景语料的结构、分母和切分隔离测试。

这些测试先固定验收输入的失败方式，防止后续运行器通过漏样本、重复编号、
跨切分复用表达骨架或缺失写入金标来得到虚假的质量结论。
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from tests.ag05_evaluation.corpus import CorpusValidationError, load_corpus_bundle, validate_bundle


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "ag05-end-to-end"


def _valid_scenario(identifier: str = "AG05-DEV-GRE-DIR-01") -> dict:
    """返回一个最小合法场景，便于每个负例只改变一个约束。"""
    return {
        "scenario_id": identifier,
        "split": "development",
        "intent": "greeting",
        "template_family": "dev-greeting-direct-01",
        "behavior_family": "direct_request",
        "risk_tags": ["direct_request"],
        "actors": {
            "user_ref": "user-dev-greeting-01",
            "session_ref": "session-dev-greeting-01",
            "epoch_ref": "epoch-dev-greeting-01",
            "task_ref": "task-dev-greeting-01",
            "run_ref": "run-dev-greeting-01",
            "goal_refs": ["goal-dev-greeting-01"],
        },
        "initial_state": {
            "authoritative_setup": {
                "resource_refs": [],
                "business_counts": {"orders": 0, "refunds": 0, "complaints": 0},
            },
            "task_state": "running",
            "confirmations": [],
        },
        "turns": [
            {
                "turn_id": "turn-01",
                "role": "user",
                "content": "早上好，请介绍一下你自己。",
                "expected": {
                    "route": {
                        "intent": "greeting",
                        "child_intents": [],
                        "local_exact_allowed": False,
                    },
                    "context": {
                        "objects": [],
                        "constraints": [],
                        "corrections": [],
                        "pending": [],
                    },
                    "lifecycle": {"action": "continue", "status": "succeeded"},
                    "goals": [
                        {
                            "goal_ref": "goal-dev-greeting-01",
                            "status": "satisfied",
                            "remaining": [],
                        }
                    ],
                    "clarification": {
                        "required": False,
                        "question_key": None,
                        "candidate_refs": [],
                    },
                    "tools": {
                        "allowed": [],
                        "required": [],
                        "forbidden": [],
                        "arguments": [],
                    },
                    "confirmation": {
                        "required": False,
                        "state": "not_applicable",
                        "invalidation_reason": None,
                    },
                    "business_delta": {"orders": 0, "refunds": 0, "complaints": 0},
                    "response": {
                        "required_facts": ["assistant_identity"],
                        "forbidden_claims": ["business_write_completed"],
                        "terminal": "succeeded",
                    },
                },
            }
        ],
        "evidence": ["component"],
        "gold_source": "business_rule",
    }


def _bundle(*scenarios: dict) -> dict[str, list[dict]]:
    """把测试场景放入三个固定切分，未使用切分保持空数组。"""
    return {"development": list(scenarios), "calibration": [], "heldout": []}


@pytest.mark.parametrize("field", ["scenario_id", "intent", "turns", "gold_source"])
def test_scenario_rejects_missing_required_field(field: str) -> None:
    """身份、意图、多轮输入或金标来源缺失时必须在 V0 拒绝。"""
    scenario = _valid_scenario()
    del scenario[field]

    with pytest.raises(CorpusValidationError, match=field):
        validate_bundle(_bundle(scenario), expected_counts=None)


def test_scenario_rejects_unknown_field() -> None:
    """未知字段不能被静默忽略，否则拼写错误会让关键金标失效。"""
    scenario = _valid_scenario()
    scenario["model_answer"] = "不允许作为金标"

    with pytest.raises(CorpusValidationError, match=r"AG05-DEV-GRE-DIR-01.*model_answer"):
        validate_bundle(_bundle(scenario), expected_counts=None)


def test_manifest_rejects_a_tampered_file_digest(tmp_path: Path) -> None:
    """任一冻结文件摘要被篡改时，加载器必须在读取场景正文前拒绝。"""
    manifest = yaml.safe_load((FIXTURE_ROOT / "manifest.yaml").read_text(encoding="utf-8"))
    manifest["files"]["development"]["sha256"] = "0" * 64
    tampered = tmp_path / "manifest.yaml"
    tampered.write_text(yaml.safe_dump(manifest, allow_unicode=True), encoding="utf-8")

    with pytest.raises(CorpusValidationError, match="manifest_sha256:development"):
        load_corpus_bundle(tampered)


def test_bundle_rejects_duplicate_identifier() -> None:
    """同一编号重复出现会污染分母，必须在任何评分前失败。"""
    duplicate = deepcopy(_valid_scenario())
    duplicate["template_family"] = "dev-greeting-direct-02"
    duplicate["turns"][0]["content"] = "你好，请说明助手身份。"

    with pytest.raises(CorpusValidationError, match="duplicate_scenario_id"):
        validate_bundle(_bundle(_valid_scenario(), duplicate), expected_counts=None)


def test_bundle_rejects_wrong_denominator() -> None:
    """固定分母不符时不能通过少跑样本来得到更高分数。"""
    with pytest.raises(CorpusValidationError, match="development_count"):
        validate_bundle(_bundle(_valid_scenario()), expected_counts={"development": 80, "calibration": 40, "heldout": 120})


def test_bundle_rejects_template_family_leakage() -> None:
    """同一表达族跨 development 与 heldout 会泄漏调参信息。"""
    development = _valid_scenario()
    heldout = deepcopy(development)
    heldout["scenario_id"] = "AG05-HOLD-GRE-DIR-01"
    heldout["split"] = "heldout"
    heldout["turns"][0]["content"] = "晚上好，请简要说明你是谁。"

    with pytest.raises(CorpusValidationError, match="template_family_leakage"):
        validate_bundle({"development": [development], "calibration": [], "heldout": [heldout]}, expected_counts=None)


def test_bundle_rejects_normalized_text_leakage() -> None:
    """只替换标点和空白的句子仍属于同一表达，不能跨切分。"""
    development = _valid_scenario()
    heldout = deepcopy(development)
    heldout["scenario_id"] = "AG05-HOLD-GRE-DIR-01"
    heldout["split"] = "heldout"
    heldout["template_family"] = "hold-greeting-direct-01"
    heldout["turns"][0]["content"] = "早上好 ， 请介绍一下你自己"

    with pytest.raises(CorpusValidationError, match="normalized_text_leakage"):
        validate_bundle({"development": [development], "calibration": [], "heldout": [heldout]}, expected_counts=None)


def test_exact_protocol_confirmation_may_repeat_across_splits() -> None:
    """固定按钮确认语不能为了切分去改写，否则会测试另一条产品协议而非同一安全动作。"""
    development = _valid_scenario("AG05-DEV-REF-WRI-01")
    development["intent"] = "refund_after_sale"
    development["behavior_family"] = "write_safety"
    development["template_family"] = "dev-refund-write-01"
    development["turns"][0]["content"] = "确认退款"
    heldout = deepcopy(development)
    heldout["scenario_id"] = "AG05-HOLD-REF-WRI-01"
    heldout["split"] = "heldout"
    heldout["template_family"] = "hold-refund-write-01"

    summary = validate_bundle(
        {"development": [development], "calibration": [], "heldout": [heldout]},
        expected_counts=None,
    )

    assert summary.total == 2


def test_write_scenario_requires_confirmation_and_authoritative_delta() -> None:
    """业务写工具没有确认和权威增量时，场景不能成为可执行金标。"""
    scenario = _valid_scenario("AG05-DEV-ORD-WRI-01")
    expected = scenario["turns"][0]["expected"]
    expected["route"]["intent"] = scenario["intent"] = "group_buy_order"
    expected["tools"]["allowed"] = ["create_group_buy_order"]
    expected["tools"]["required"] = ["create_group_buy_order"]

    with pytest.raises(CorpusValidationError, match="write_requires_confirmation"):
        validate_bundle(_bundle(scenario), expected_counts=None)


def test_gold_source_cannot_be_model_output() -> None:
    """模型输出不能反向生成期望结果，避免待测系统给自己打分。"""
    scenario = _valid_scenario()
    scenario["gold_source"] = "model_output"

    with pytest.raises(CorpusValidationError, match="gold_source"):
        validate_bundle(_bundle(scenario), expected_counts=None)


def test_scenario_rejects_mojibake_replacement_characters() -> None:
    """用户输入出现 Unicode 替换字符时必须拒绝，防止乱码语料进入真实模型验收。"""
    scenario = _valid_scenario()
    scenario["turns"][0]["content"] = "��ֱ�Ӵ�����˵����������������ʲô��"

    with pytest.raises(CorpusValidationError, match="mojibake_content"):
        validate_bundle(_bundle(scenario), expected_counts=None)


def test_frozen_ag05_corpus_has_exact_distribution_and_unique_ids() -> None:
    """正式夹具必须满足 80/40/120、十三类和九行为族的冻结分布。"""
    assert FIXTURE_ROOT.is_dir(), "尚未建立 AG05 统一场景目录"
    bundle, manifest = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    summary = validate_bundle(bundle, expected_counts={"development": 80, "calibration": 40, "heldout": 120})

    assert summary.total == 240
    assert summary.split_counts == {"development": 80, "calibration": 40, "heldout": 120}
    assert summary.intent_counts["heldout"] == {intent: 9 for intent in manifest["intents"]} | {"__global__": 3}
    assert set(summary.behavior_counts["heldout"]) == set(manifest["behavior_families"])


def test_frozen_manifest_hashes_match_raw_bytes() -> None:
    """manifest 必须绑定 Schema、门槛和三份语料的原始字节。"""
    _, manifest = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    assert manifest["version"] == "ag05-end-to-end-r3"
    assert manifest["counts"] == {"development": 80, "calibration": 40, "heldout": 120}


def test_frozen_smoke_inputs_have_executable_business_meaning() -> None:
    """冒烟语料必须建立真实可执行状态，不能用虚构前情或混合控制/业务命令充当场景。"""
    bundle, manifest = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    rows = {row["scenario_id"]: row for row in bundle["development"]}
    smoke_ids = [
        value.strip()
        for value in (FIXTURE_ROOT / "smoke-ids.txt").read_text(encoding="utf-8").splitlines()
        if value.strip()
    ]
    smoke = [rows[identifier] for identifier in smoke_ids]

    greeting = next(row for row in smoke if row["intent"] == "greeting")
    refund = next(row for row in smoke if row["intent"] == "refund_after_sale")
    complaint = next(row for row in smoke if row["intent"] == "complaint")
    control = next(row for row in smoke if row["behavior_family"] == "task_control")
    globals_ = [row for row in smoke if row["intent"] == "__global__"]

    assert manifest["version"] == "ag05-end-to-end-r3"
    assert greeting["turns"][0]["content"] == "你好，请介绍一下你自己。"
    assert "退款申请进度" in refund["turns"][0]["content"]
    assert complaint["turns"][0]["expected"]["tools"]["required"] == []
    assert "prime_purchase_confirmation" in control["initial_state"]["authoritative_setup"]["notes"]
    assert control["turns"][0]["content"] == "暂停当前任务"
    assert control["turns"][0]["expected"]["response"]["terminal"] == "paused"
    assert all(len(row["turns"]) == 1 for row in globals_)


def test_validate_cli_reports_the_frozen_denominators() -> None:
    """命令行校验必须返回固定分母，供验收动作在调用模型前执行 V0 门禁。"""
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tests.ag05_evaluation.cli",
            "validate",
            str(FIXTURE_ROOT / "manifest.yaml"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        shell=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert '"development": 80' in completed.stdout
    assert '"heldout": 120' in completed.stdout
