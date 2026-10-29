"""formal-r5 外部连接恢复轮次的冻结清单隔离测试。"""

from __future__ import annotations

import json


def test_r5_configuration_uses_new_processes_and_preserves_r4_failure(monkeypatch, tmp_path):
    """r5 继续固定 r20，但必须换 r23/r33 并冻结 r4 首题失败。"""

    from tests.knowledge import prepare_formal_r5_freeze as candidate

    evidence = tmp_path / "evidence"
    repository = tmp_path / "repository"
    evidence.mkdir()
    repository.mkdir()
    (evidence / "spring-process-r23.json").write_text(json.dumps({"pid": 23}), encoding="utf-8")
    (evidence / "agent-process-r33.json").write_text(json.dumps({"pid": 33}), encoding="utf-8")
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
        (evidence / "formal-r5" / "preflight-private.json").read_text(encoding="utf-8")
    )
    assert config["process_pids"] == {"spring": 23, "agent": 33, "mysql": 41}
    assert config["candidate"]["spring_snapshot"] == "backend-runtime-r20"
    paths = {path.replace("\\", "/") for path in config["files"]}
    assert any(path.endswith("formal-r4/quality-machine-summary.json") for path in paths)
    assert any(path.endswith("formal-r4/FQ2-purchase-flow-01/observation.json") for path in paths)
    assert any(path.endswith("formal-preflight-r5/summary.json") for path in paths)
