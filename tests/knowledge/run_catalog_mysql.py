"""运行真实MySQL知识目录验收：凭据通过环境传递，只新建任务专用验收库，保留每轮日志。"""

import json
import os
import subprocess
import sys
import hashlib
from pathlib import Path
import pymysql
from tests.knowledge.private_mysql import ROOT


def run(label):
    """执行固定JUnit类；轮次必须新建，失败不清库或删除样本，退出码原样返回。"""
    if label not in {"red-r1", "green-r1", "green-r2"}:
        raise ValueError("未登记的验收轮次")
    target = ROOT / ("catalog-mysql-" + label + ".log")
    if target.exists():
        raise RuntimeError("证据已存在，不能覆盖")
    # 每次执行前固定实际源码字节，后续修复不能改变该轮可复核身份。
    phone = Path("D:/project/phone-agent/.worktrees/codex/ag08-knowledge-qa/backend")
    snapshot = ROOT / ("catalog-mysql-" + label + "-sources")
    snapshot.mkdir()
    identities = []
    for path in [phone / "src/main/java/com/fandazi/feature/support/KnowledgeCatalog.java",
                 phone / "src/test/java/com/fandazi/feature/support/KnowledgeCatalogMysqlTest.java",
                 phone / "src/main/resources/db/migration/V2026102901__knowledge_authority.sql"]:
        content = path.read_bytes()
        (snapshot / path.name).write_bytes(content)
        identities.append(dict(path=str(path), sha256=hashlib.sha256(content).hexdigest()))
    (snapshot / "manifest.json").write_text(json.dumps(identities, indent=2), "utf-8")
    private = json.loads((ROOT / "mysql-private.json").read_text("utf-8"))
    connection = pymysql.connect(host="127.0.0.1", port=19336, user=private["username"], password=private["password"])
    try:
        with connection.cursor() as cursor:
            cursor.execute("CREATE DATABASE IF NOT EXISTS ag08_knowledge_acceptance CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    finally:
        connection.close()
    environment = dict(os.environ, JAVA_HOME="C:/Users/caid0/.jdks/ms-17.0.17",
        JAVA_TOOL_OPTIONS="-Dfile.encoding=UTF-8 -Dsun.stdout.encoding=UTF-8 -Dsun.stderr.encoding=UTF-8",
        AG08_CATALOG_MYSQL_URL="jdbc:mysql://127.0.0.1:19336/ag08_knowledge_acceptance?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC",
        AG08_CATALOG_MYSQL_USER=private["username"], AG08_CATALOG_MYSQL_PASSWORD=private["password"])
    # 不使用shell拼接或命令行密码；日志留本任务目录，验收库永远不指向共享13336。
    command = ["D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd", "-Dtest=KnowledgeCatalogMysqlTest", "test"]
    with target.open("xb") as log:
        result = subprocess.run(command, cwd="D:/project/phone-agent/.worktrees/codex/ag08-knowledge-qa/backend",
                                env=environment, stdout=log, stderr=log, timeout=180)
    with (ROOT / ("catalog-mysql-" + label + "-exit.json")).open("x", encoding="utf-8") as stream:
        json.dump(dict(exit_code=result.returncode, command=command), stream, indent=2)
    print(json.dumps(dict(exit_code=result.returncode, evidence=target.name)))
    return result.returncode


if __name__ == "__main__":
    sys.exit(run(sys.argv[1]))
