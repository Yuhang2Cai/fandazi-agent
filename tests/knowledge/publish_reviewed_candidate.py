"""把 r19 随包审核稿显式发布到 AG08 私有 MySQL，并保存发布前后权威回读。

正常服务重启故意不覆盖运维选择，因此正式候选必须通过无 Web 维护命令发布新 release。
本驱动不打印凭据或正文；失败保留日志和数据库状态，不自动重试、不清理历史发布。
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess

import pymysql

from tests.knowledge.private_mysql import ROOT


EXPECTED_RELEASE = "ag08-reviewed-20261029-r2"
EXPECTED_VERSIONS = {
    "purchase-flow": "20261029-r2",
    "refund-eligibility": "20261029-r2",
    "platform-rules": "20261029-r2",
    "review-eligibility": "20261029-r2",
}
EXPECTED_TERMS = {
    "purchase-flow": {"挑选套餐", "资金流转", "查看券"},
    "refund-eligibility": {"有效订单及支付事实"},
    "platform-rules": {"团购相关功能", "模拟交易范围", "不开放的能力"},
    "review-eligibility": {"带核销记录"},
}


def _connect(private: dict[str, str]):
    """仅连接本任务 19336/fandazi_ai；凭据来自忽略目录，不进入命令行。"""

    return pymysql.connect(
        host="127.0.0.1",
        port=19336,
        user=private["username"],
        password=private["password"],
        database="fandazi_ai",
        cursorclass=pymysql.cursors.DictCursor,
    )


def _state(private: dict[str, str]) -> dict[str, object]:
    """读取活动发布和四条变更元数据；只保存版本及词项存在性，不复制审核正文。"""

    connection = _connect(private)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT active_release,generation FROM knowledge_head WHERE singleton_id=1")
            head = cursor.fetchone()
            cursor.execute(
                "SELECT entry_id,entry_version,entry_json FROM knowledge_entries "
                "WHERE release_id=%s AND entry_id IN (%s,%s,%s,%s) ORDER BY entry_id",
                (head["active_release"], *EXPECTED_VERSIONS),
            )
            entries = []
            for row in cursor.fetchall():
                metadata = json.loads(row["entry_json"])
                expected_terms = EXPECTED_TERMS[row["entry_id"]]
                entries.append(
                    {
                        "id": row["entry_id"],
                        "version": row["entry_version"],
                        "expected_terms_present": sorted(expected_terms.intersection(metadata.get("terms", []))),
                        "expected_term_count": len(expected_terms),
                    }
                )
            return {"head": head, "entries": entries}
    finally:
        connection.close()


def _save(path: Path, value: object) -> None:
    """证据文件只能新建，确保失败与修复前状态不能被后来运行覆盖。"""

    with path.open("x", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, indent=2)


def main() -> int:
    """核对 r1 前态、执行一次维护发布，并验证 r2 活动目录的完整版本身份。"""

    jar = ROOT / "backend-runtime-r19/backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar"
    publication = ROOT / "backend-runtime-r19/backend/src/main/resources/knowledge/reviewed-r1.json"
    summary = json.loads((ROOT / "backend-candidate-r19-summary-r1.json").read_text(encoding="utf-8"))
    if hashlib.sha256(jar.read_bytes()).hexdigest() != summary["jar"]["sha256"]:
        raise RuntimeError("r19 JAR 与全量通过摘要不一致")
    document = json.loads(publication.read_text(encoding="utf-8"))
    if document.get("releaseId") != EXPECTED_RELEASE:
        raise RuntimeError("r19 审核稿发布身份不符")

    private = json.loads((ROOT / "mysql-private.json").read_text(encoding="utf-8"))
    before = _state(private)
    _save(ROOT / "reviewed-r2-publish-before.json", before)
    if before["head"]["active_release"] != "ag08-reviewed-20261029-r1":
        raise RuntimeError("发布前活动版本不是已登记 r1，拒绝猜测或覆盖")
    if any(row["expected_terms_present"] for row in before["entries"]):
        raise RuntimeError("发布前数据库已含 r2 词项，拒绝重复发布")

    secrets = json.loads((ROOT / "service-private.json").read_text(encoding="utf-8"))
    environment = dict(
        os.environ,
        DB_URL=(
            "jdbc:mysql://127.0.0.1:19336/fandazi_ai"
            "?serverTimezone=UTC&allowPublicKeyRetrieval=true&useSSL=false"
        ),
        DB_USERNAME=private["username"],
        DB_PASSWORD=private["password"],
        SEED_ENABLED="false",
        AGENT_TASK_LIFECYCLE_ENABLED="false",
        AGENT_TASK_RECONCILE_ENABLED="false",
        AGENT_GOAL_RECOVERY_ENABLED="false",
        AGENT_SERVICE_URL="http://127.0.0.1:19391",
        **secrets,
    )
    java = Path("C:/Users/caid0/.jdks/ms-17.0.17/bin/java.exe")
    command = [
        str(java),
        "-Dfile.encoding=UTF-8",
        "-Xmx384m",
        "-jar",
        str(jar),
        "--spring.main.web-application-type=none",
        "--knowledge.command=publish",
        "--knowledge.file=" + str(publication),
    ]
    log_path = ROOT / "reviewed-r2-publish.log"
    with log_path.open("xb") as output:
        result = subprocess.run(
            command,
            cwd=jar.parents[1],
            env=environment,
            stdout=output,
            stderr=subprocess.STDOUT,
            timeout=90,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    _save(
        ROOT / "reviewed-r2-publish-exit.json",
        {
            "exit_code": result.returncode,
            "jar_sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
            "release": EXPECTED_RELEASE,
            "log": log_path.name,
            "credentials_recorded": False,
        },
    )
    after = _state(private)
    _save(ROOT / "reviewed-r2-publish-after.json", after)
    if result.returncode != 0:
        return result.returncode
    by_id = {row["id"]: row for row in after["entries"]}
    valid = bool(
        after["head"]["active_release"] == EXPECTED_RELEASE
        and set(by_id) == set(EXPECTED_VERSIONS)
        and all(by_id[entry_id]["version"] == version for entry_id, version in EXPECTED_VERSIONS.items())
        and all(
            len(by_id[entry_id]["expected_terms_present"]) == by_id[entry_id]["expected_term_count"]
            for entry_id in EXPECTED_VERSIONS
        )
    )
    print(json.dumps({"published": valid, "release": after["head"]["active_release"]}, ensure_ascii=False))
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
