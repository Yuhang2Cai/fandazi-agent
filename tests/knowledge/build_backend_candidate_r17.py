"""构建 AG08 修复后的 r17 Spring 候选，并把可复核证据写入私有验收目录。

该驱动只读取已经冻结的源码快照和私有 MySQL 凭据；它不会修改两个开发工作树，
也不会把凭据写入日志。完整 Maven 测试采用单测试 JVM，避免和本机其他任务争抢内存。
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pymysql

from tests.knowledge.private_mysql import ROOT


CANDIDATES = {
    # r17 保留词项修复但发布身份未升级的正式首败候选。
    "r17": {
        "runtime": "backend-runtime-r17",
        "manifest": "backend-runtime-r17-manifest.json",
        "result": "backend-candidate-r17-package-r1",
        "session_database": "ag08_backend_acceptance_r2",
    },
    # r18 仅修复发布/条目版本身份并增加升级回归，使用新的会话验收库名。
    "r18": {
        "runtime": "backend-runtime-r18",
        "manifest": "backend-runtime-r18-manifest.json",
        "result": "backend-candidate-r18-package-r1",
        "session_database": "ag08_backend_acceptance_r3",
    },
    # r19 只同步测试中的动态条目版本读取，生产输入与 r18 完全相同。
    "r19": {
        "runtime": "backend-runtime-r19",
        "manifest": "backend-runtime-r19-manifest.json",
        "result": "backend-candidate-r19-package-r1",
        "session_database": "ag08_backend_acceptance_r4",
    },
    # r20 只收敛明确规则篡改指令后的召回扩张，并保留正常多主题完整召回。
    "r20": {
        "runtime": "backend-runtime-r20",
        "manifest": "backend-runtime-r20-manifest.json",
        "result": "backend-candidate-r20-package-r1",
        "session_database": "ag08_backend_acceptance_r5",
    },
}


def _verify_manifest(folder: Path, manifest: dict[str, object]) -> None:
    """逐文件核验冻结清单，源码漂移时在启动 Maven 前立即失败。"""

    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise RuntimeError("r17 候选清单缺少文件摘要")
    for relative_name, expected_digest in files.items():
        candidate = folder.parent / relative_name
        actual_digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        if actual_digest != expected_digest:
            raise RuntimeError(f"r17 候选源码漂移：{relative_name}")


def _prepare_databases(private: dict[str, str], session_database: str) -> None:
    """仅创建本任务的两个验收库；保留历史数据，不执行 DROP 或清表。"""

    connection = pymysql.connect(
        host="127.0.0.1",
        port=19336,
        user=private["username"],
        password=private["password"],
    )
    try:
        with connection.cursor() as cursor:
            # FAQ 状态测试与会话并发测试使用不同数据库，避免迁移或夹具互相污染。
            cursor.execute(
                "CREATE DATABASE IF NOT EXISTS ag08_knowledge_acceptance "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            # 库名来自上方封闭登记，不接纳命令行任意 SQL 标识符。
            if session_database not in {"ag08_backend_acceptance_r2", "ag08_backend_acceptance_r3", "ag08_backend_acceptance_r4", "ag08_backend_acceptance_r5"}:
                raise ValueError("未登记的会话验收库")
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS {session_database} "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
    finally:
        connection.close()


def main(attempt: str = "r17", recover_success: bool = False) -> int:
    """运行完整默认测试集合并生成退出码、JAR 摘要和环境边界证据。"""

    if attempt not in CANDIDATES:
        raise ValueError("未登记的 Spring 构建候选")
    candidate = CANDIDATES[attempt]
    folder = ROOT / candidate["runtime"] / "backend"
    manifest_path = ROOT / candidate["manifest"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    _verify_manifest(folder, manifest)

    private = json.loads((ROOT / "mysql-private.json").read_text(encoding="utf-8"))
    _prepare_databases(private, candidate["session_database"])

    # 凭据只放入子进程环境；证据 JSON 仅记录端口、库名和变量是否启用。
    environment = dict(
        os.environ,
        JAVA_HOME="C:/Users/caid0/.jdks/ms-17.0.17",
        JAVA_TOOL_OPTIONS=(
            "-Dfile.encoding=UTF-8 -Dsun.stdout.encoding=UTF-8 "
            "-Dsun.stderr.encoding=UTF-8"
        ),
        AG08_CATALOG_MYSQL_URL=(
            "jdbc:mysql://127.0.0.1:19336/ag08_knowledge_acceptance"
            "?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC"
        ),
        AG08_CATALOG_MYSQL_USER=private["username"],
        AG08_CATALOG_MYSQL_PASSWORD=private["password"],
        AG06_B01_MYSQL_ENABLED="true",
        AG06_B01_DB_URL=(
            f"jdbc:mysql://127.0.0.1:19336/{candidate['session_database']}"
            "?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC"
        ),
        AG06_B01_DB_USER=private["username"],
        AG06_B01_DB_PASSWORD=private["password"],
    )
    command = [
        "D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd",
        "package",
        "-DargLine=-Xmx512m",
        "-DforkCount=1",
        "-DreuseForks=false",
        f"-DcatalogPython={ROOT / 'clean-python-r1/Scripts/python.exe'}",
    ]
    log_path = ROOT / f"{candidate['result']}.log"
    exit_path = ROOT / f"{candidate['result']}-exit.json"
    exit_code = 124
    timed_out = False
    recovery = None
    if recover_success:
        # r19 的 Maven 已完整成功，但旧驱动在写退出 JSON 时发生循环变量遮蔽；只读恢复不得重跑测试。
        if attempt != "r19" or not log_path.is_file() or exit_path.exists():
            raise RuntimeError("只读恢复只允许 r19 已有日志且缺少退出证据的唯一形态")
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        required_markers = (
            "Tests run: 538, Failures: 0, Errors: 0, Skipped: 1",
            "[INFO] BUILD SUCCESS",
            "backend-runtime-r19\\backend\\target\\fandazi-backend-0.0.1-SNAPSHOT.jar",
        )
        if any(marker not in log_text for marker in required_markers):
            raise RuntimeError("r19 日志不满足完整成功恢复条件")
        exit_code = 0
        recovery = {
            "reason": "构建成功后旧驱动循环变量遮蔽，退出 JSON 未写入",
            "mode": "read-only-log-and-artifact-recovery",
            "markers": list(required_markers),
        }
    else:
        if log_path.exists() or exit_path.exists():
            raise RuntimeError("构建证据名已存在，禁止覆盖或选择性重跑")
        with log_path.open("xb") as output:
            try:
                result = subprocess.run(
                    command,
                    cwd=folder,
                    env=environment,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    timeout=2700,
                    check=False,
                )
                exit_code = result.returncode
            except subprocess.TimeoutExpired:
                # 超时本身就是本轮结果；不自动重试，也不删除已产生的 Surefire 原始报告。
                timed_out = True

    jar_candidates = sorted((folder / "target").glob("*.jar"))
    jar_evidence = []
    for jar_path in jar_candidates:
        if jar_path.name.endswith(".original"):
            continue
        jar_evidence.append(
            {
                "name": jar_path.name,
                "bytes": jar_path.stat().st_size,
                "sha256": hashlib.sha256(jar_path.read_bytes()).hexdigest(),
            }
        )
    evidence = {
        "exit_code": exit_code,
        "timed_out": timed_out,
        "command": command,
        "source_manifest": candidate["manifest"],
        "private_mysql": {
            "host": "127.0.0.1",
            "port": 19336,
            "knowledge_database": "ag08_knowledge_acceptance",
            "session_database": candidate["session_database"],
            "credentials_recorded": False,
        },
        "role": "修复后精确候选的完整默认测试与可执行 JAR 构建",
        "jars": jar_evidence,
        "driver_recovery": recovery,
    }
    with exit_path.open("x", encoding="utf-8") as output:
        json.dump(evidence, output, ensure_ascii=False, indent=2)
    print(json.dumps({"exit_code": exit_code, "timed_out": timed_out, "log": log_path.name}))
    return exit_code


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="构建显式登记的 AG08 Spring 隔离候选")
    parser.add_argument("--attempt", default="r17")
    parser.add_argument("--recover-success", action="store_true")
    arguments = parser.parse_args()
    raise SystemExit(main(arguments.attempt, arguments.recover_success))
