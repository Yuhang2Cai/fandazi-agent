"""准备发布身份修复后的 formal-r3 一次性 F3 输入清单。

本脚本只汇总已经通过的 r19/r21/r31 候选、显式发布前后回读和原冻结输入，
不发送业务请求，也不读取账号令牌。关键摘要使用预先核对的常量，避免候选发生
漂移后再由当前文件内容反向“认可”新版本。
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.knowledge.private_mysql import ROOT


REPOSITORY = Path(__file__).resolve().parents[2]
EXPECTED_CASES = "d98ca2bb800ae9c5eb0dbfec94e304ef65c374016e6d326f6930df809f75eed0"
EXPECTED_BACKEND_MANIFEST = "ef1b9f65477ba4cf5cac45ce17007c697d86abde8e78bc492e99793318ea5e66"
EXPECTED_AGENT_MANIFEST = "79cf9cf26b97e8cab9a0e9f33419f2e81f8ae8c589b1aaca824ef9412301c086"
EXPECTED_REVIEWED_CONTENT = "fc672e226d46cd3382a7471a1994b73aadd3a55dde5a3c1e72bb35172dfb8dbc"
EXPECTED_SPRING_JAR = "95f61cb7c545cd2b3385c0b230200771aaaeef1015f0255f36a99a2a4f143081"
EXPECTED_APK = "a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70"


def _absolute(relative: str) -> str:
    """把仓库相对路径固定成绝对路径，供冻结器逐文件重新计算摘要。"""

    return str((REPOSITORY / relative).resolve())


def _evidence(relative: str) -> str:
    """返回私有证据路径；这里只组装名称，文件存在性与摘要由冻结器复核。"""

    return str((ROOT / relative).resolve())


def _mysql_server_pid(identity: dict[str, object]) -> int:
    """从包装进程和真实 mysqld 中选择服务进程，拒绝含糊或猜测的身份。"""

    launcher_pid = int(identity["launcherPid"])
    servers = [row for row in identity["processes"] if int(row["pid"]) != launcher_pid]
    if len(servers) != 1:
        raise RuntimeError("MySQL 身份中真实服务进程数量不是 1")
    return int(servers[0]["pid"])


def main() -> None:
    """生成 formal-r3 私有预检配置；目标目录存在时拒绝覆盖历史采样。"""

    folder = ROOT / "formal-r3"
    folder.mkdir(exist_ok=False)

    # 三项身份来自本轮实际就绪服务；这里只登记 PID，冻结器会再次核对创建时刻。
    spring_identity = json.loads((ROOT / "spring-process-r21.json").read_text(encoding="utf-8"))
    agent_identity = json.loads((ROOT / "agent-process-r31.json").read_text(encoding="utf-8"))
    mysql_identity = json.loads((ROOT / "mysql-process-r4.json").read_text(encoding="utf-8"))

    cases = _absolute("tests/knowledge/formal-cases-r2.json")
    reviewed = _evidence(
        "backend-runtime-r19/backend/src/main/resources/knowledge/reviewed-r1.json"
    )
    backend_manifest = _evidence("backend-runtime-r19-manifest.json")
    agent_manifest = _evidence("agent-runtime-r18-manifest.json")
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
        _absolute("tests/knowledge/publish_reviewed_candidate.py"),
        _absolute("tests/knowledge/prepare_formal_r3_freeze.py"),
        _absolute("tests/knowledge/test_prepare_formal_r3_freeze.py"),
        _absolute("tests/knowledge/test_formal_runner.py"),
        _absolute("tests/knowledge/test_formal_scoring.py"),
        _absolute("tests/knowledge/test_formal_service_attempts.py"),
        _absolute("tests/knowledge/test_formal_smoke.py"),
        reviewed,
        backend_manifest,
        agent_manifest,
        _evidence("backend-candidate-r19-summary-r1.json"),
        _evidence("backend-candidate-r19-package-r1-exit.json"),
        # r19 全量构建已重新覆盖生产测试；退役组件排除边界仍复用未变化 POM 的原证据。
        _evidence("backend-candidate-r16-ag08-exclusions-r1-exit.json"),
        _evidence("candidate-regression-r4.xml"),
        _evidence("candidate-regression-r4-exit.json"),
        _evidence("reviewed-r2-publish-before.json"),
        _evidence("reviewed-r2-publish-after.json"),
        _evidence("reviewed-r2-publish-exit.json"),
        _evidence("prepare-formal-r3-green-r2.xml"),
        _evidence("formal-drivers-r3-final-r3.xml"),
        _evidence("formal-preflight-r3/summary.json"),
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
        # 固定八个核心主题各两题与四道复合题；冻结器还会按声明重新验证分层。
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
                "backend-runtime-r19/backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar"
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
            "agent_snapshot": "agent-runtime-r18",
            "spring_branch": "codex/ag08-knowledge-qa",
            "spring_head": "afa44da6826c07b33a06ece4d3797082904aaa23",
            "spring_snapshot": "backend-runtime-r19",
            "spring_jar_sha256": EXPECTED_SPRING_JAR,
            "knowledge_release": "ag08-reviewed-20261029-r2",
            "note": (
                "formal-r1/r2 首败永久保留；r19 以新 release 显式发布用户审校正文不变的同义召回词，"
                "formal-r3 从头运行完整固定集"
            ),
        },
    }
    output = folder / "preflight-private.json"
    with output.open("x", encoding="utf-8") as stream:
        json.dump(config, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"output": str(output), "files": len(files)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
