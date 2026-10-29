"""formal-r9 性能评分驱动复验的冻结清单隔离测试。"""

from __future__ import annotations

import json


def test_r9_reuses_passed_quality_and_newdoc_but_preserves_r8_performance_failure(
    monkeypatch, tmp_path
):
    """r9 只能重跑性能，并冻结 r8 身份误评分首败、修复红绿证据与已通过阶段。"""
    from tests.knowledge import prepare_formal_r9_freeze as candidate

    evidence = tmp_path / "evidence"
    repository = tmp_path / "repository"
    evidence.mkdir()
    repository.mkdir()
    (evidence / "spring-process-r24.json").write_text(
        json.dumps({"pid": 24}), encoding="utf-8"
    )
    (evidence / "agent-process-r34.json").write_text(
        json.dumps({"pid": 34}), encoding="utf-8"
    )
    (evidence / "mysql-process-r4.json").write_text(
        json.dumps(
            {
                "launcherPid": 40,
                "processes": [
                    {"pid": 40, "createTime": 1.0},
                    {"pid": 41, "createTime": 2.0},
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(candidate, "ROOT", evidence)
    monkeypatch.setattr(candidate, "REPOSITORY", repository)

    candidate.main()

    config = json.loads(
        (evidence / "formal-r9" / "preflight-private.json").read_text(encoding="utf-8")
    )
    assert config["process_pids"] == {"spring": 24, "agent": 34, "mysql": 41}
    assert config["candidate"]["agent_snapshot"] == "agent-runtime-r19"
    assert config["candidate"]["spring_snapshot"] == "backend-runtime-r20"
    assert config["candidate"]["retry_scope"] == "performance-only"
    paths = {path.replace("\\", "/") for path in config["files"]}
    assert any(path.endswith("formal-r6/quality-machine-summary.json") for path in paths)
    assert any(path.endswith("formal-r6/semantic-review-r1.json") for path in paths)
    assert any(path.endswith("formal-r8/newdoc/newdoc-summary.json") for path in paths)
    assert any(path.endswith("formal-r8/newdoc/semantic-review-r1.json") for path in paths)
    assert any(path.endswith("formal-r8/performance/C1-summary.json") for path in paths)
    assert any(path.endswith("formal-r8/performance/matrix-summary.json") for path in paths)
    assert any(path.endswith("performance-identity-red-r1.xml") for path in paths)
    assert any(path.endswith("performance-identity-green-r2.xml") for path in paths)

