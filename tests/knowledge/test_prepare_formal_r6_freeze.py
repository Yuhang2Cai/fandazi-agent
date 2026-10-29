"""formal-r6 FAQ 预准入修复轮次的冻结清单隔离测试。"""

from __future__ import annotations

import json


def test_r6_configuration_uses_agent_r19_and_preserves_r5_failure(monkeypatch, tmp_path):
    """r6 必须换 r24/r34/Agent r19，同时冻结 r5 首败与 r6 完整回归。"""
    from tests.knowledge import prepare_formal_r6_freeze as candidate

    evidence = tmp_path / "evidence"
    repository = tmp_path / "repository"
    evidence.mkdir()
    repository.mkdir()
    (evidence / "spring-process-r24.json").write_text(json.dumps({"pid": 24}), encoding="utf-8")
    (evidence / "agent-process-r34.json").write_text(json.dumps({"pid": 34}), encoding="utf-8")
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
        (evidence / "formal-r6" / "preflight-private.json").read_text(encoding="utf-8")
    )
    assert config["process_pids"] == {"spring": 24, "agent": 34, "mysql": 41}
    assert config["candidate"]["agent_snapshot"] == "agent-runtime-r19"
    assert config["candidate"]["spring_snapshot"] == "backend-runtime-r20"
    paths = {path.replace("\\", "/") for path in config["files"]}
    assert any(path.endswith("formal-r5/FQ2-refund-eligibility-01/observation.json") for path in paths)
    assert any(path.endswith("candidate-regression-r5-exit.json") for path in paths)
    assert any(path.endswith("candidate-regression-r6-exit.json") for path in paths)
    assert any(path.endswith("formal-drivers-r6-final-r1.xml") for path in paths)
    assert any(path.endswith("formal-preflight-r6/summary.json") for path in paths)
