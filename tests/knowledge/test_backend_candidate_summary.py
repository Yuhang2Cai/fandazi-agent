"""Spring 候选复用汇总器的反例：防止测试修复掩盖生产输入变化或丢失失败分母。"""

import json
from pathlib import Path

import pytest


def test_manifest_comparison_rejects_any_production_input_change(tmp_path: Path) -> None:
    """若 r14 到 r16 间任一生产源码摘要变化，复用旧全量结果必须被拒绝。"""
    from tests.knowledge import summarize_backend_candidate

    old = {"files": {"backend/src/main/java/A.java": "old", "backend/src/test/java/ATest.java": "same"}}
    new = {"files": {"backend/src/main/java/A.java": "new", "backend/src/test/java/ATest.java": "same"}}
    old_path = tmp_path / "old.json"
    new_path = tmp_path / "new.json"
    old_path.write_text(json.dumps(old), encoding="utf-8")
    new_path.write_text(json.dumps(new), encoding="utf-8")

    with pytest.raises(RuntimeError, match="生产输入发生变化"):
        summarize_backend_candidate.compare_manifests(old_path, new_path)


def test_junit_summary_keeps_tests_failures_errors_and_skips(tmp_path: Path) -> None:
    """JUnit 汇总必须逐项保留失败、错误与跳过，不能只统计成功用例或报告文件数。"""
    from tests.knowledge import summarize_backend_candidate

    report = tmp_path / "TEST-sample.xml"
    report.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<testsuite name="sample" tests="4" failures="1" errors="1" skipped="1" time="2.5"/>',
        encoding="utf-8",
    )

    assert summarize_backend_candidate.summarize_junit(tmp_path) == {
        "report_files": 1,
        "tests": 4,
        "failures": 1,
        "errors": 1,
        "skipped": 1,
        "time_seconds": 2.5,
    }

