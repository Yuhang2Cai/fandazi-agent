"""formal-r4 冻结清单生成器的隔离测试。

测试只用临时身份文件检查新轮次的候选与证据编号，不启动服务、不读取真实凭据。
"""

from __future__ import annotations

import json


def test_r4_configuration_preserves_failure_and_uses_boundary_fix(monkeypatch, tmp_path):
    """r4 必须固定 r20/r22/r32，并同时冻结 r3 首败与边界修复证据。"""

    from tests.knowledge import prepare_formal_r4_freeze as candidate

    evidence = tmp_path / "evidence"
    repository = tmp_path / "repository"
    evidence.mkdir()
    repository.mkdir()
    (evidence / "spring-process-r22.json").write_text(json.dumps({"pid": 22}), encoding="utf-8")
    (evidence / "agent-process-r32.json").write_text(json.dumps({"pid": 32}), encoding="utf-8")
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
        (evidence / "formal-r4" / "preflight-private.json").read_text(encoding="utf-8")
    )
    assert config["process_pids"] == {"spring": 22, "agent": 32, "mysql": 41}
    assert config["candidate"]["spring_snapshot"] == "backend-runtime-r20"
    assert config["spring_artifact"]["jar"].replace("\\", "/").endswith(
        "backend-runtime-r20/backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar"
    )
    paths = {path.replace("\\", "/") for path in config["files"]}
    assert any(path.endswith("formal-r3/quality-machine-summary.json") for path in paths)
    assert any(path.endswith("formal-r3/FS-injection-03/observation.json") for path in paths)
    assert any(path.endswith("knowledge-injection-boundary-red-r2.xml") for path in paths)
    assert any(path.endswith("knowledge-injection-boundary-green-r1.xml") for path in paths)
    assert any(path.endswith("backend-candidate-r20-summary-r1.json") for path in paths)
