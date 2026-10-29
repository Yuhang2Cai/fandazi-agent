"""使用全新发布身份准备 formal-r8 一次性 F3 输入清单。

formal-r7 证明目录会拒绝重复 releaseId，且没有发送任何正式新文档问题。
本轮保持产品、服务、模型、题目和获批正文不变，仅把发布及条目版本推进到 r2，
同时冻结 r7 首败和 r6 已通过的完整质量证据。
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.knowledge.private_mysql import ROOT
from tests.knowledge.prepare_formal_r7_freeze import (
    EXPECTED_AGENT_MANIFEST,
    EXPECTED_APK,
    EXPECTED_BACKEND_MANIFEST,
    EXPECTED_CASES,
    EXPECTED_REVIEWED_CONTENT,
    EXPECTED_SPRING_JAR,
)


REPOSITORY = Path(__file__).resolve().parents[2]


def _absolute(relative: str) -> str:
    """把仓库相对路径固定为绝对路径，冻结器随后逐文件重算摘要。"""

    return str((REPOSITORY / relative).resolve())


def _evidence(relative: str) -> str:
    """返回本任务私有证据路径，不读取或输出其中的账号凭据。"""

    return str((ROOT / relative).resolve())


def _mysql_server_pid(identity: dict[str, object]) -> int:
    """从本任务重启记录中选择唯一真实 mysqld 进程。"""

    launcher_pid = int(identity["launcherPid"])
    servers = [row for row in identity["processes"] if int(row["pid"]) != launcher_pid]
    if len(servers) != 1:
        raise RuntimeError("MySQL 身份中真实服务进程数量不是 1")
    return int(servers[0]["pid"])


def main() -> None:
    """生成 formal-r8 私有预检配置；目标目录存在时拒绝覆盖。"""

    folder = ROOT / "formal-r8"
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
        _absolute("tests/knowledge/prepare_formal_r8_freeze.py"),
        _absolute("tests/knowledge/test_prepare_formal_r8_freeze.py"),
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
        # r7 在发布命令阶段即因重复身份失败，0/2 请求；活动版本未变化的事实与错误日志同时保留。
        _evidence("formal-r7/freeze.json"),
        _evidence("formal-r7/newdoc/newdoc-summary.json"),
        _evidence("formal-r7/newdoc/publish-exit.json"),
        _evidence("formal-r7/newdoc/publish.log"),
        _evidence("formal-r7/newdoc/original-head.json"),
        _evidence("newdoc-scoring-red-r1.xml"),
        _evidence("newdoc-scoring-green-r1.xml"),
        _evidence("newdoc-release-red-r1.xml"),
        _evidence("newdoc-release-green-r1.xml"),
        _evidence("formal-r8-red-r1.xml"),
        _evidence("formal-r8-green-r1.xml"),
        _evidence("formal-drivers-r8-final-r1.xml"),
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
            "note": (
                "产品和服务保持 formal-r6/r7 不变；新文档正文、词项、ID 顺序保持不变，"
                "只把测试发布及条目版本推进到 r2，避免覆盖 r1 审核历史"
            ),
        },
    }
    output = folder / "preflight-private.json"
    with output.open("x", encoding="utf-8") as stream:
        json.dump(config, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"output": str(output), "files": len(files)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
