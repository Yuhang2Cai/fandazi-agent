"""formal-r3 冻结清单生成器的隔离测试。

测试不读取真实凭据或启动服务，只用临时身份文件确认修复后的正式轮次不会误用
formal-r2 的 r17/r20/r30 产物，也不会遗漏一次性知识发布的前后回读证据。
"""

from __future__ import annotations

import json


def test_r3_configuration_uses_versioned_publication_candidate(monkeypatch, tmp_path):
    """r3 必须固定 r19/r21/r31，并把发布前后证据纳入不可变文件清单。"""

    from tests.knowledge import prepare_formal_r3_freeze as candidate

    evidence = tmp_path / "evidence"
    repository = tmp_path / "repository"
    evidence.mkdir()
    repository.mkdir()
    (evidence / "spring-process-r21.json").write_text(
        json.dumps({"pid": 21}), encoding="utf-8"
    )
    (evidence / "agent-process-r31.json").write_text(
        json.dumps({"pid": 31}), encoding="utf-8"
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
        (evidence / "formal-r3" / "preflight-private.json").read_text(encoding="utf-8")
    )
    assert config["process_pids"] == {"spring": 21, "agent": 31, "mysql": 41}
    assert config["candidate"]["spring_snapshot"] == "backend-runtime-r19"
    assert config["candidate"]["agent_snapshot"] == "agent-runtime-r18"
    assert config["spring_artifact"]["jar"].replace("\\", "/").endswith(
        "backend-runtime-r19/backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar"
    )
    frozen_names = {path.replace("\\", "/").rsplit("/", 1)[-1] for path in config["files"]}
    assert {
        "reviewed-r2-publish-before.json",
        "reviewed-r2-publish-after.json",
        "reviewed-r2-publish-exit.json",
        "formal-drivers-r3-final-r3.xml",
        "summary.json",
    }.issubset(frozen_names)
