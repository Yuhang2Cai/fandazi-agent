"""formal-r7 新文档评分驱动修正后的冻结清单隔离测试。"""

from __future__ import annotations

import json


def test_r7_reuses_product_identity_and_preserves_r6_newdoc_failure(monkeypatch, tmp_path):
    """r7 只变更验收驱动，必须复用 r19/r20 产品并冻结 r6 质量与新文档首败。"""
    from tests.knowledge import prepare_formal_r7_freeze as candidate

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
        (evidence / "formal-r7" / "preflight-private.json").read_text(encoding="utf-8")
    )
    assert config["process_pids"] == {"spring": 24, "agent": 34, "mysql": 41}
    assert config["candidate"]["agent_snapshot"] == "agent-runtime-r19"
    assert config["candidate"]["spring_snapshot"] == "backend-runtime-r20"
    paths = {path.replace("\\", "/") for path in config["files"]}
    assert any(path.endswith("formal-r6/quality-machine-summary.json") for path in paths)
    assert any(path.endswith("formal-r6/semantic-review-r1.json") for path in paths)
    assert any(path.endswith("formal-r6/newdoc/newdoc-summary.json") for path in paths)
    assert any(path.endswith("formal-r6/newdoc/FN-new-purchase-voucher/observation.json") for path in paths)
    assert any(path.endswith("newdoc-scoring-red-r1.xml") for path in paths)
    assert any(path.endswith("newdoc-scoring-green-r1.xml") for path in paths)
    assert any(path.endswith("formal-preflight-r6/summary.json") for path in paths)
