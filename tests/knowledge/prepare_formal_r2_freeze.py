"""准备修复后 formal-r2 的一次性 F3 输入清单。

该脚本只汇总已经通过的 r17/r20/r30 证据与原冻结规格，不发送业务请求，
不读取账号令牌。输出中的摘要采用事先核对的常量，避免发生漂移后再动态“认可”新文件。
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.knowledge.private_mysql import ROOT


REPOSITORY = Path(__file__).resolve().parents[2]
EXPECTED_CASES = "d98ca2bb800ae9c5eb0dbfec94e304ef65c374016e6d326f6930df809f75eed0"
EXPECTED_BACKEND_MANIFEST = "3f18000956e340b0c0bf5c73de1f5da54563788ce555f79ab9e5852e73fec697"
EXPECTED_AGENT_MANIFEST = "79cf9cf26b97e8cab9a0e9f33419f2e81f8ae8c589b1aaca824ef9412301c086"
EXPECTED_REVIEWED_CONTENT = "0e0764b265b1e86dde0bf5f374382b2c1743fa1fcc9979226978547bf85f932f"
EXPECTED_SPRING_JAR = "c4bdf0648227f07111b7897ecbc5f28d6697e8fda51469a62bce297939dfb192"
EXPECTED_APK = "a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70"


def _absolute(relative: str) -> str:
    """把仓库相对路径固定成绝对路径，供 F3 逐文件重新计算摘要。"""

    return str((REPOSITORY / relative).resolve())


def _evidence(relative: str) -> str:
    """返回私有验收目录文件的绝对路径；调用方仍需由冻结器核验其存在与摘要。"""

    return str((ROOT / relative).resolve())


def main() -> None:
    """生成 formal-r2 私有预检配置；目录或文件已存在时拒绝覆盖。"""

    folder = ROOT / "formal-r2"
    folder.mkdir(exist_ok=False)

    spring_identity = json.loads((ROOT / "spring-process-r20.json").read_text(encoding="utf-8"))
    agent_identity = json.loads((ROOT / "agent-process-r30.json").read_text(encoding="utf-8"))
    mysql_identity = json.loads((ROOT / "mysql-process-r4.json").read_text(encoding="utf-8"))
    # r4 记录含包装与真实服务进程；固定当前已知监听 PID，冻结器随后还会核创建时刻。
    mysql_process = next(row for row in mysql_identity["processes"] if int(row["pid"]) == 78132)

    cases = _absolute("tests/knowledge/formal-cases-r2.json")
    reviewed = _evidence("backend-runtime-r17/backend/src/main/resources/knowledge/reviewed-r1.json")
    backend_manifest = _evidence("backend-runtime-r17-manifest.json")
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
        _absolute("tests/knowledge/test_formal_runner.py"),
        _absolute("tests/knowledge/test_formal_scoring.py"),
        _absolute("tests/knowledge/test_formal_service_attempts.py"),
        _absolute("tests/knowledge/test_formal_smoke.py"),
        reviewed,
        backend_manifest,
        agent_manifest,
        _evidence("backend-candidate-r17-summary-r1.json"),
        _evidence("backend-candidate-r17-package-r1-exit.json"),
        # 退役测试排除只依赖未变化的 POM 和组件边界，保留原结论并在最终报告注明复用理由。
        _evidence("backend-candidate-r16-ag08-exclusions-r1-exit.json"),
        _evidence("candidate-regression-r4.xml"),
        _evidence("candidate-regression-r4-exit.json"),
        _evidence("formal-drivers-r2-final-r1.xml"),
        _evidence("formal-preflight-r2/summary.json"),
        _evidence("android-build-r2-exit.json"),
        _evidence("ui-greeting-green-r1-exit.json"),
        _evidence("ui-chat-readback-r1-exit.json"),
        _evidence("ui-help-expected-r1.json"),
        _evidence("ui-emulator-stop-r2.json"),
        _evidence("apk-cleanup-r1.json"),
    ]
    config = {
        "critical_identities": {
            "spec": files[0],
            "content_review": files[2],
        },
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
            "jar": _evidence("backend-runtime-r17/backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar"),
        },
        "apk": {
            "path": "C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk",
            "sha256": EXPECTED_APK,
        },
        "process_pids": {
            "spring": int(spring_identity["pid"]),
            "agent": int(agent_identity["pid"]),
            "mysql": int(mysql_process["pid"]),
        },
        "candidate": {
            "agent_branch": "codex/ag08-knowledge-qa",
            "agent_head": "d3fd4777a88bcc9a478106bea1dc3dd28cb31e09",
            "agent_snapshot": "agent-runtime-r18",
            "spring_branch": "codex/ag08-knowledge-qa",
            "spring_head": "afa44da6826c07b33a06ece4d3797082904aaa23",
            "spring_snapshot": "backend-runtime-r17",
            "spring_jar_sha256": EXPECTED_SPRING_JAR,
            "note": "原 formal-r1 第四题失败永久保留；r17 仅扩展用户审校词项，formal-r2 从头运行完整固定集",
        },
    }
    output = folder / "preflight-private.json"
    with output.open("x", encoding="utf-8") as stream:
        json.dump(config, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"output": str(output), "files": len(files)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
