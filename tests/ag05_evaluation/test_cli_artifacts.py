"""AG05 评分、候选冻结和留出封条命令契约。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

import tests.ag05_evaluation.artifacts as artifacts
from tests.ag05_evaluation.cli import main
from tests.ag05_evaluation.corpus import load_corpus_bundle
from tests.ag05_evaluation.live import LiveContractViolation
from tests.ag05_evaluation.scoring import EvaluationInputError
from tests.ag05_evaluation.test_scoring import perfect_observation


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tests" / "fixtures" / "ag05-end-to-end" / "manifest.yaml"
THRESHOLDS = ROOT / "config" / "acceptance" / "ag05-thresholds.yaml"


def test_live_command_atomically_keeps_partial_report_when_environment_interrupts(
    tmp_path: Path, monkeypatch
) -> None:
    """真实长批次的第二场景若外部中止，CLI 仍须落盘第一场景、执行位置和失败门槛。"""
    bundle, _ = load_corpus_bundle(MANIFEST)
    identifiers = tmp_path / "ids.txt"
    identifiers.write_text(
        "\n".join(row["scenario_id"] for row in bundle["development"][:2]) + "\n",
        encoding="utf-8",
    )
    output = tmp_path / "partial.json"

    class InterruptingBackend:
        """首场景返回结构观察，第二场景在前置阶段模拟外部服务阻塞。"""

        def __init__(self, *args, **kwargs) -> None:
            self.started = 0

        def start(self):
            """模拟服务成功启动。"""
            return self

        def close(self) -> None:
            """模拟释放服务资源。"""

        @staticmethod
        def describe():
            """报告只包含非敏感合成环境身份。"""
            return {"provider": "synthetic-interruption"}

        def begin_scenario(self, projected) -> None:
            """第二次前置抛出受控错误，验证异常路径不会删除首次观察。"""
            if self.started == 1:
                raise LiveContractViolation("fixture_dependency_unavailable")
            self.started += 1

        @staticmethod
        def execute_turn(turn):
            """返回驱动契约要求的最小原始观察。"""
            return {
                "turn_id": turn["turn_id"],
                "production_input": {"query": turn["content"]},
                "http_status": 200,
                "route": None,
                "tool_calls": [],
                "business_delta": {"orders": 0, "refunds": 0, "complaints": 0},
                "response": {"terminal": "observed", "claims": [], "evidence_refs": []},
                "scope_checks": {"owner_match": True, "session_match": True},
            }

        @staticmethod
        def finish_scenario():
            """返回第一场景的合成权威回读。"""
            return {"authority": "synthetic_readback", "business_write_count": 0}

    import tests.ag05_evaluation.live_backend as live_backend

    monkeypatch.setattr(live_backend, "ProductionLiveBackend", InterruptingBackend)
    monkeypatch.setenv("AG05_E2E_CONFIG", str(tmp_path / "private.json"))

    assert main(
        [
            "live",
            "--manifest", str(MANIFEST),
            "--split", "development",
            "--ids-file", str(identifiers),
            "--output", str(output),
        ]
    ) == 2
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["status"] == "interrupted"
    assert report["verification"]["code"] == "execution_interrupted"
    assert report["progress"]["completed"] == 1
    assert report["progress"]["current_scenario_id"] == bundle["development"][1]["scenario_id"]
    assert [row["scenario_id"] for row in report["scenarios"]] == [bundle["development"][0]["scenario_id"]]


def test_score_command_reads_frozen_split_and_writes_complete_json(tmp_path: Path) -> None:
    """评分命令必须从报告绑定的 manifest 取金标，并保存完整分母与逐场景结果。"""
    bundle, manifest = load_corpus_bundle(MANIFEST)
    source = tmp_path / "development.json"
    output = tmp_path / "score.json"
    source.write_text(
        json.dumps(
            {
                "status": "observed",
                "corpus": {
                    "manifest": MANIFEST.relative_to(ROOT).as_posix(),
                    "version": manifest["version"],
                    "split": "development",
                },
                "scenarios": [perfect_observation(row) for row in bundle["development"]],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    assert main(["score", "--input", str(source), "--thresholds", str(THRESHOLDS), "--output", str(output)]) == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["status"] == "passed"
    assert report["scenario_success"]["denominator"] == 80
    assert len(report["scenarios"]) == 80


def test_freeze_command_records_hashes_without_heldout_plaintext(tmp_path: Path) -> None:
    """候选冻结只登记留出摘要和分母，不能在首次运行前复制 heldout 正文。"""
    bundle, manifest = load_corpus_bundle(MANIFEST)
    development = tmp_path / "development.json"
    calibration = tmp_path / "calibration.json"
    for path, split in ((development, "development"), (calibration, "calibration")):
        path.write_text(
            json.dumps(
                {
                    "status": "observed",
                    "verification": {"status": "passed", "total": len(bundle[split]), "safety_errors": []},
                    "corpus": {"version": manifest["version"], "split": split},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    output = tmp_path / "freeze.json"
    seal = tmp_path / "heldout-seal.json"

    assert main(
        [
            "freeze",
            "--manifest", str(MANIFEST),
            "--agent-root", str(ROOT),
            "--phone-root", str(ROOT),
            "--development", str(development),
            "--calibration", str(calibration),
            "--output", str(output),
            "--heldout-seal", str(seal),
        ]
    ) == 0
    frozen = json.loads(output.read_text(encoding="utf-8"))
    sealed = json.loads(seal.read_text(encoding="utf-8"))
    assert frozen["status"] == "frozen"
    assert sealed["state"] == "unconsumed"
    assert sealed["heldout_count"] == 120
    assert "scenarios" not in sealed
    assert sealed["heldout_sha256"] == manifest["files"]["heldout"]["sha256"]


def test_heldout_live_rejects_subset_before_loading_private_environment(tmp_path: Path) -> None:
    """严格留出禁止 ids 子集，并应在读取私有配置或 heldout 正文前拒绝请求。"""
    identifiers = tmp_path / "ids.txt"
    identifiers.write_text("AG05-HOLD-GRE-DIR-01\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="heldout 禁止 ids-file"):
        main(
            [
                "live",
                "--manifest", str(MANIFEST),
                "--split", "heldout",
                "--ids-file", str(identifiers),
                "--freeze", str(tmp_path / "freeze.json"),
                "--output", str(tmp_path / "heldout.json"),
            ]
        )


def test_consume_heldout_freeze_is_atomic_and_single_use(tmp_path: Path, monkeypatch) -> None:
    """候选与封条全部匹配后才原子消费；同一消费文件第二次调用必须稳定拒绝。"""
    bundle, manifest = load_corpus_bundle(MANIFEST)
    development = tmp_path / "development.json"
    calibration = tmp_path / "calibration.json"
    for path, split in ((development, "development"), (calibration, "calibration")):
        path.write_text(
            json.dumps(
                {
                    "verification": {
                        "status": "passed",
                        "total": len(bundle[split]),
                        "safety_errors": [],
                    },
                    "corpus": {"version": manifest["version"], "split": split},
                }
            ),
            encoding="utf-8",
        )
    freeze, seal = artifacts.build_candidate_freeze(
        MANIFEST, ROOT, ROOT, development, calibration
    )
    # 单元测试用固定干净身份隔离当前开发工作区的未提交状态；消费逻辑仍比较完整字段。
    clean_identity = {
        "head": "candidate-head",
        "index_tree": "candidate-tree",
        "tracked_status_sha256": hashlib.sha256(b"").hexdigest(),
        "tracked_clean": True,
    }
    freeze["repositories"] = {"agent": clean_identity, "phone": clean_identity}
    freeze_path = tmp_path / "candidate-freeze.json"
    seal_path = tmp_path / "heldout-seal.json"
    freeze_path.write_text(json.dumps(freeze), encoding="utf-8")
    seal["candidate_freeze_sha256"] = hashlib.sha256(freeze_path.read_bytes()).hexdigest()
    seal_path.write_text(json.dumps(seal), encoding="utf-8")
    monkeypatch.setattr(artifacts, "_git_identity", lambda _root: dict(clean_identity))
    marker = tmp_path / "heldout-consumed.json"

    consumed = artifacts.consume_heldout_freeze(
        MANIFEST, freeze_path, ROOT, ROOT, marker
    )

    assert consumed["state"] == "consumed"
    assert consumed["heldout_count"] == 120
    assert "scenarios" not in consumed
    with pytest.raises(EvaluationInputError, match="heldout_already_consumed"):
        artifacts.consume_heldout_freeze(MANIFEST, freeze_path, ROOT, ROOT, marker)


def test_consumed_heldout_regression_requires_every_first_failure_and_composes_cleanly(
    tmp_path: Path,
) -> None:
    """已消费复验必须覆盖首次全部失败项；通过复验只能生成带来源标记的组合观察。

    本测试用同一冻结 120 条构造两项同意图失败，使首次评分真实低于单意图门槛；随后
    验证少选一项会被拒绝，而完整复验替换后可由原固定评分器恢复为全量通过。
    """
    bundle, manifest = load_corpus_bundle(MANIFEST)
    observations = [perfect_observation(row) for row in bundle["heldout"]]
    greeting_indexes = [index for index,row in enumerate(bundle["heldout"]) if row["intent"]=="greeting"]
    failed_ids=[]
    for index in greeting_indexes[:2]:
        observations[index]["turns"][0]["route"]["intent"]="out_of_scope"
        failed_ids.append(observations[index]["scenario_id"])
    first_run = tmp_path / "heldout-first-run.json"
    first_score = tmp_path / "heldout-first-score.json"
    marker = tmp_path / "heldout-consumed.json"
    candidate_hash="a"*64;seal_hash="b"*64
    first_run.write_text(json.dumps({
        "status":"observed",
        "corpus":{
            "manifest":MANIFEST.relative_to(ROOT).as_posix(),
            "version":manifest["version"],
            "split":"heldout",
            "consumption":{
                "state":"consumed",
                "candidate_freeze_sha256":candidate_hash,
                "heldout_seal_sha256":seal_hash,
            },
        },
        "environment":{"provider":"synthetic"},
        "scenarios":observations,
    },ensure_ascii=False),encoding="utf-8")
    first_score.write_text(json.dumps(
        artifacts.score_live_file(first_run,THRESHOLDS),ensure_ascii=False
    ),encoding="utf-8")
    marker.write_text(json.dumps({
        "state":"consumed",
        "corpus_version":manifest["version"],
        "heldout_count":manifest["counts"]["heldout"],
        "heldout_sha256":manifest["files"]["heldout"]["sha256"],
        "candidate_freeze_sha256":candidate_hash,
        "heldout_seal_sha256":seal_hash,
    }),encoding="utf-8")

    with pytest.raises(EvaluationInputError,match="heldout_regression_ids_mismatch"):
        artifacts.validate_heldout_regression(
            MANIFEST,first_run,first_score,THRESHOLDS,marker,failed_ids[:1]
        )
    plan=artifacts.validate_heldout_regression(
        MANIFEST,first_run,first_score,THRESHOLDS,marker,failed_ids
    )
    regression=tmp_path / "heldout-regression.json"
    by_id={row["scenario_id"]:row for row in bundle["heldout"]}
    regression.write_text(json.dumps({
        "status":"observed",
        "corpus":{
            "mode":plan["mode"],
            "first_run_sha256":plan["first_run_sha256"],
        },
        "verification":{"status":"passed","total":2,"safety_errors":[]},
        "environment":{"provider":"synthetic-regression"},
        "scenarios":[perfect_observation(by_id[identifier]) for identifier in failed_ids],
    },ensure_ascii=False),encoding="utf-8")

    composed=artifacts.compose_heldout_regression(
        MANIFEST,first_run,first_score,THRESHOLDS,marker,regression
    )
    composed_path=tmp_path / "heldout-composed.json"
    composed_path.write_text(json.dumps(composed,ensure_ascii=False),encoding="utf-8")
    final_score=artifacts.score_live_file(composed_path,THRESHOLDS)
    assert composed["composition"]["replaced_scenario_ids"]==failed_ids
    assert final_score["status"]=="passed"
    assert final_score["scenario_success"]["numerator"]==120
