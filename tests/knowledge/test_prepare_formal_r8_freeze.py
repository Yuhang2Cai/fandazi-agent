"""formal-r8 新发布身份复验的冻结清单隔离测试。"""

from __future__ import annotations

import json


def test_r8_uses_newdoc_r2_and_preserves_duplicate_release_failure(monkeypatch, tmp_path):
    """r8 必须只换新文档发布身份，同时冻结 r7 重复发布首败和原版本保持证据。"""
    from tests.knowledge import prepare_formal_r8_freeze as candidate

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
        (evidence / "formal-r8" / "preflight-private.json").read_text(encoding="utf-8")
    )
    assert config["process_pids"] == {"spring": 24, "agent": 34, "mysql": 41}
    assert config["candidate"]["agent_snapshot"] == "agent-runtime-r19"
    assert config["candidate"]["spring_snapshot"] == "backend-runtime-r20"
    assert config["newdoc_publication"].replace("\\", "/").endswith(
        "tests/knowledge/formal-newdoc-publication-r2.json"
    )
    paths = {path.replace("\\", "/") for path in config["files"]}
    assert any(path.endswith("formal-r7/newdoc/newdoc-summary.json") for path in paths)
    assert any(path.endswith("formal-r7/newdoc/publish-exit.json") for path in paths)
    assert any(path.endswith("formal-r7/newdoc/original-head.json") for path in paths)
    assert any(path.endswith("newdoc-release-red-r1.xml") for path in paths)
    assert any(path.endswith("newdoc-release-green-r1.xml") for path in paths)
    assert any(path.endswith("formal-r6/quality-machine-summary.json") for path in paths)
    assert any(path.endswith("formal-r6/semantic-review-r1.json") for path in paths)
