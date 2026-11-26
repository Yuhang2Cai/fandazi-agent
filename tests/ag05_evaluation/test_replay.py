"""AG05 240 场景只读结构回放测试。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tests.ag05_evaluation.adapters import structural_replay
from tests.ag05_evaluation.corpus import load_corpus_bundle


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "ag05-end-to-end"


def test_structural_replay_visits_each_scenario_once_without_business_writes() -> None:
    """三切分 240 个 ID 必须恰好一次，heldout 只做协议检查且不输出质量分。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    report = structural_replay(bundle)
    assert report["total"] == 240
    assert len(report["scenario_ids"]) == len(set(report["scenario_ids"])) == 240
    assert report["split_counts"] == {"development": 80, "calibration": 40, "heldout": 120}
    assert report["business_write_count"] == 0
    assert "quality" not in report and "score" not in report


def test_replay_cli_writes_the_same_read_only_summary(tmp_path: Path) -> None:
    """受信 CLI 只输出结构摘要，供 V3 动作保存证据。"""
    output = tmp_path / "replay.json"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tests.ag05_evaluation.cli",
            "replay",
            "--manifest",
            str(FIXTURE_ROOT / "manifest.yaml"),
            "--output",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        shell=False,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["total"] == 240
    assert payload["business_write_count"] == 0
