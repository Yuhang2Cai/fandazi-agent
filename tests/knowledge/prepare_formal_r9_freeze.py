"""准备 formal-r9 性能评分驱动修复后的单次 F3 输入清单。

产品候选、服务进程、冻结题集、模型预算与知识内容均保持 formal-r8 不变。
formal-r9 只重跑性能矩阵：复用 formal-r6 已通过质量和 formal-r8 已通过新文档，
同时冻结 formal-r8 的 20 条身份误评分首败及驱动红绿证据，禁止覆盖或混算。
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.knowledge.private_mysql import ROOT
from tests.knowledge.prepare_formal_r8_freeze import (
    EXPECTED_AGENT_MANIFEST,
    EXPECTED_APK,
    EXPECTED_BACKEND_MANIFEST,
    EXPECTED_CASES,
    EXPECTED_REVIEWED_CONTENT,
    EXPECTED_SPRING_JAR,
)


REPOSITORY = Path(__file__).resolve().parents[2]


def _absolute(relative: str) -> str:
    """把仓库相对路径固定为绝对路径，供冻结器逐文件重算摘要。"""

    return str((REPOSITORY / relative).resolve())


def _evidence(relative: str) -> str:
    """返回本任务私有证据路径；这里只登记路径，不读取或输出账号凭据。"""

    return str((ROOT / relative).resolve())


def _mysql_server_pid(identity: dict[str, object]) -> int:
    """从本任务 MySQL 身份记录中选择唯一真实服务进程。"""

    launcher_pid = int(identity["launcherPid"])
    servers = [row for row in identity["processes"] if int(row["pid"]) != launcher_pid]
    if len(servers) != 1:
        raise RuntimeError("MySQL 身份中真实服务进程数量不是 1")
    return int(servers[0]["pid"])


def _r8_observations() -> list[str]:
    """登记 r8 已发送的全部 C1 观察证据，确保 20 条同源首败不会被摘要掩盖。"""

    performance = ROOT / "formal-r8" / "performance"
    return [str(path.resolve()) for path in sorted(performance.glob("C1-*/observation.json"))]


def main() -> None:
    """生成 formal-r9 私有预检配置；目标目录存在时拒绝覆盖。"""

    folder = ROOT / "formal-r9"
    folder.mkdir(exist_ok=False)
    spring_identity = json.loads((ROOT / "spring-process-r24.json").read_text(encoding="utf-8"))
    agent_identity = json.loads((ROOT / "agent-process-r34.json").read_text(encoding="utf-8"))
    mysql_identity = json.loads((ROOT / "mysql-process-r4.json").read_text(encoding="utf-8"))

    cases = _absolute("tests/knowledge/formal-cases-r2.json")
    newdoc_publication = _absolute("tests/knowledge/formal-newdoc-publication-r2.json")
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
        newdoc_publication,
        _absolute("tests/knowledge/formal-newdoc-cases-r1.json"),
        _absolute("tests/knowledge/formal_attempts.py"),
        _absolute("tests/knowledge/formal_runner.py"),
        _absolute("tests/knowledge/formal_scoring.py"),
        _absolute("tests/knowledge/formal_performance.py"),
        _absolute("tests/knowledge/formal_newdoc.py"),
        _absolute("tests/knowledge/freeze_formal.py"),
        _absolute("tests/knowledge/formal_smoke.py"),
        _absolute("tests/knowledge/prepare_formal_r9_freeze.py"),
        _absolute("tests/knowledge/test_prepare_formal_r9_freeze.py"),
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
        _evidence("formal-r6/freeze.json"),
        _evidence("formal-r6/quality-machine-summary.json"),
        _evidence("formal-r6/semantic-review-r1.json"),
        # 新文档已在相同产品与服务上通过；语义审阅与恢复活动版本证据一并复用。
        _evidence("formal-r8/freeze.json"),
        _evidence("formal-r8/newdoc/newdoc-summary.json"),
        _evidence("formal-r8/newdoc/semantic-review-r1.json"),
        _evidence("formal-r8/newdoc/original-head.json"),
        _evidence("formal-r8/newdoc/restore-original-exit.json"),
        _evidence("formal-r8/newdoc/restore-original.log"),
        # r8 性能首败不能删除：汇总与 20 条观察共同证明仅 identity 断言失败。
        _evidence("formal-r8/performance/C1-summary.json"),
        _evidence("formal-r8/performance/matrix-summary.json"),
        *_r8_observations(),
        _evidence("performance-identity-red-r1.xml"),
        _evidence("performance-identity-green-r2.xml"),
        _evidence("formal-r9-red-r1.xml"),
        _evidence("formal-r9-green-r1.xml"),
        _evidence("formal-r9-freeze-red-r1.xml"),
        _evidence("formal-r9-freeze-green-r1.xml"),
        _evidence("formal-drivers-r9-final-r1.xml"),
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
        "newdoc_publication": newdoc_publication,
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
            "retry_scope": "performance-only",
            "note": (
                "产品、服务、题集和模型预算保持 formal-r8 不变；仅修复性能观察的身份评分视图，"
                "保留外层 C1/C2/C4 证据主键并用新账号重跑完整性能矩阵"
            ),
        },
    }
    output = folder / "preflight-private.json"
    with output.open("x", encoding="utf-8") as stream:
        json.dump(config, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"output": str(output), "files": len(files)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
