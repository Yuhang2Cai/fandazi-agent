"""AG05 评分、候选冻结和留出封条命令契约。"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from tests.ag05_evaluation.cli import main
from tests.ag05_evaluation.corpus import load_corpus_bundle
from tests.ag05_evaluation.test_scoring import perfect_observation


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tests" / "fixtures" / "ag05-end-to-end" / "manifest.yaml"
THRESHOLDS = ROOT / "config" / "acceptance" / "ag05-thresholds.yaml"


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
