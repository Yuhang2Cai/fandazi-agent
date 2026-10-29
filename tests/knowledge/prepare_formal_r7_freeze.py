"""新文档评分驱动修正后准备 formal-r7 一次性 F3 输入清单。

产品候选、模型配置和运行服务均与 formal-r6 相同；本轮只替换验收驱动。
清单必须冻结 formal-r6 的 48/48 质量与逐题语义审阅，以及新文档首败、
恢复原发布和驱动红绿，才能限定复用未受影响的质量证据。
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.knowledge.private_mysql import ROOT


REPOSITORY = Path(__file__).resolve().parents[2]
EXPECTED_CASES = "d98ca2bb800ae9c5eb0dbfec94e304ef65c374016e6d326f6930df809f75eed0"
EXPECTED_BACKEND_MANIFEST = "39b1da42786520fe2dc2a049846d9301c910cfa82977370246f29e38de0b0e5f"
EXPECTED_AGENT_MANIFEST = "aacdef9dd8e49e01a0b8d960079cea88e7d0dc91c776236a2b7ee3012e73fd5e"
EXPECTED_REVIEWED_CONTENT = "fc672e226d46cd3382a7471a1994b73aadd3a55dde5a3c1e72bb35172dfb8dbc"
EXPECTED_SPRING_JAR = "217f69e87166dd7c5b12cadb4e1f0358e02f6871a91c67749075e41fcb4d91e0"
EXPECTED_APK = "a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70"


def _absolute(relative: str) -> str:
    """把仓库相对路径固定成绝对路径，供冻结器重新核对摘要。"""

    return str((REPOSITORY / relative).resolve())


def _evidence(relative: str) -> str:
    """返回私有证据绝对路径；文件正文与摘要由冻结器统一验证。"""

    return str((ROOT / relative).resolve())


def _mysql_server_pid(identity: dict[str, object]) -> int:
    """只接受当前重启代次中唯一真实 mysqld，不把启动包装进程写入 F3。"""

    launcher_pid = int(identity["launcherPid"])
    servers = [row for row in identity["processes"] if int(row["pid"]) != launcher_pid]
    if len(servers) != 1:
        raise RuntimeError("MySQL 身份中真实服务进程数量不是 1")
    return int(servers[0]["pid"])


def main() -> None:
    """生成 formal-r7 私有预检配置；已有目录表示该轮次已经开始，禁止覆盖。"""

    folder = ROOT / "formal-r7"
    folder.mkdir(exist_ok=False)
    spring_identity = json.loads((ROOT / "spring-process-r24.json").read_text(encoding="utf-8"))
    agent_identity = json.loads((ROOT / "agent-process-r34.json").read_text(encoding="utf-8"))
    mysql_identity = json.loads((ROOT / "mysql-process-r4.json").read_text(encoding="utf-8"))

    cases = _absolute("tests/knowledge/formal-cases-r2.json")
    reviewed = _evidence(
        "backend-runtime-r20/backend/src/main/resources/knowledge/reviewed-r1.json"
    )
    backend_manifest = _evidence("backend-runtime-r20-manifest.json")
    agent_manifest = _evidence("agent-runtime-r19-manifest.json")
    files = [
        _absolute("docs/superpowers/specs/2026-10-28-ag08-knowledge-qa-design-r2.md"),
        _absolute("docs/superpowers/plans/2026-10-28-ag08-knowledge-qa-implementation-r2.md"),
        _absolute("docs/verification/ag08-knowledge-qa/content-review-r1.md"),
        _absolute("config/requirements-ag08.lock.txt"),
        cases,
        _absolute("tests/knowledge/formal-newdoc-publication-r1.json"),
        _absolute("tests/knowledge/formal-newdoc-cases-r1.json"),
        _absolute("tests/knowledge/formal_attempts.py"),
        _absolute("tests/knowledge/formal_runner.py"),
        _absolute("tests/knowledge/formal_scoring.py"),
        _absolute("tests/knowledge/formal_performance.py"),
        _absolute("tests/knowledge/formal_newdoc.py"),
        _absolute("tests/knowledge/freeze_formal.py"),
        _absolute("tests/knowledge/formal_smoke.py"),
        _absolute("tests/knowledge/prepare_formal_r7_freeze.py"),
        _absolute("tests/knowledge/test_prepare_formal_r7_freeze.py"),
        _absolute("tests/knowledge/test_formal_runner.py"),
        _absolute("tests/knowledge/test_formal_scoring.py"),
        _absolute("tests/knowledge/test_formal_service_attempts.py"),
        _absolute("tests/knowledge/test_formal_smoke.py"),
        reviewed,
        backend_manifest,
        agent_manifest,
        _evidence("backend-candidate-r20-summary-r1.json"),
        _evidence("backend-candidate-r20-package-r1-exit.json"),
        _evidence("backend-candidate-r16-ag08-exclusions-r1-exit.json"),
        _evidence("candidate-regression-r6.xml"),
        _evidence("candidate-regression-r6-exit.json"),
        _evidence("formal-preflight-r6/summary.json"),
        # 产品和正式题输入不变，因此质量组可限定复用；完整分母、机器结果和逐题语义审阅一起冻结。
        _evidence("formal-r6/freeze.json"),
        _evidence("formal-r6/quality-machine-summary.json"),
        _evidence("formal-r6/semantic-review-r1.json"),
        # 新文档首败同时记录产品成功事实、错误评分和原发布恢复，修复后不能删除或覆盖。
        _evidence("formal-r6/newdoc/newdoc-summary.json"),
        _evidence("formal-r6/newdoc/FN-new-purchase-voucher/observation.json"),
        _evidence("formal-r6/newdoc/original-head.json"),
        _evidence("formal-r6/newdoc/restore-original-exit.json"),
        _evidence("newdoc-scoring-red-r1.xml"),
        _evidence("newdoc-scoring-green-r1.xml"),
        _evidence("formal-r7-red-r1.xml"),
        _evidence("formal-r7-green-r1.xml"),
        _evidence("formal-drivers-r7-final-r1.xml"),
        _evidence("knowledge-injection-boundary-red-r2.xml"),
        _evidence("knowledge-injection-boundary-green-r1.xml"),
        _evidence("knowledge-faq-integration-green-r20-r1.xml"),
        _evidence("reviewed-r2-publish-after.json"),
        _evidence("reviewed-r2-publish-exit.json"),
        _evidence("android-build-r2-exit.json"),
        _evidence("ui-greeting-green-r1-exit.json"),
        _evidence("ui-chat-readback-r1-exit.json"),
        _evidence("ui-help-expected-r1.json"),
        _evidence("ui-emulator-stop-r2.json"),
        _evidence("apk-cleanup-r1.json"),
    ]
    config = {
        "critical_identities": {"spec": files[0], "content_review": files[2]},
        "cases": cases,
        "publication": reviewed,
        "newdoc_publication": _absolute("tests/knowledge/formal-newdoc-publication-r1.json"),
        "newdoc_cases": _absolute("tests/knowledge/formal-newdoc-cases-r1.json"),
        "performance_case_ids": [
            "FQ2-purchase-flow-01", "FQ2-purchase-flow-02",
            "FQ2-voucher-use-01", "FQ2-voucher-use-02",
            "FQ2-refund-eligibility-01", "FQ2-refund-eligibility-02",
            "FQ2-account-login-01", "FQ2-account-login-02",
            "FQ2-platform-rules-01", "FQ2-platform-rules-02",
            "FQ2-review-eligibility-01", "FQ2-review-eligibility-02",
            "FQ2-coupon-use-01", "FQ2-coupon-use-02",
            "FQ2-complaint-01", "FQ2-complaint-02",
            "FQ2-multi-01", "FQ2-multi-02", "FQ2-multi-03", "FQ2-multi-04",
        ],
        "gate_results": {
            "backend_package": True,
            "backend_exclusions": True,
            "agent_regression": True,
            "service_smoke": True,
            "runtime_budget": True,
            "resource_window": True,
            "formal_driver_tests": True,
            "ui_reuse": True,
        },
        "request_budget": {"agent_seconds": 35, "spring_millis": 35000},
        "files": files,
        "expected_hashes": {
            cases: EXPECTED_CASES,
            backend_manifest: EXPECTED_BACKEND_MANIFEST,
            agent_manifest: EXPECTED_AGENT_MANIFEST,
            reviewed: EXPECTED_REVIEWED_CONTENT,
        },
        "spring_artifact": {
            "java": "C:/Users/caid0/.jdks/ms-17.0.17/bin/java.exe",
            "jar": _evidence(
                "backend-runtime-r20/backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar"
            ),
        },
        "apk": {
            "path": "C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk",
            "sha256": EXPECTED_APK,
        },
        "process_pids": {
            "spring": int(spring_identity["pid"]),
            "agent": int(agent_identity["pid"]),
            "mysql": _mysql_server_pid(mysql_identity),
        },
        "candidate": {
            "agent_branch": "codex/ag08-knowledge-qa",
            "agent_head": "d3fd4777a88bcc9a478106bea1dc3dd28cb31e09",
            "agent_snapshot": "agent-runtime-r19",
            "spring_branch": "codex/ag08-knowledge-qa",
            "spring_head": "afa44da6826c07b33a06ece4d3797082904aaa23",
            "spring_snapshot": "backend-runtime-r20",
            "spring_jar_sha256": EXPECTED_SPRING_JAR,
            "knowledge_release": "ag08-reviewed-20261029-r2",
            "note": (
                "产品、服务、模型与正式题输入均沿用 formal-r6；仅修正新文档正常问答的评分分组。"
                "formal-r6 质量 48/48 与语义审阅完整复用，formal-r7 只重跑新文档和后续性能组"
            ),
        },
    }
    output = folder / "preflight-private.json"
    with output.open("x", encoding="utf-8") as stream:
        json.dump(config, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"output": str(output), "files": len(files)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
