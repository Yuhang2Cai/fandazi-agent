"""AG08私有MySQL前置：只创建本任务目录/实例，不连接、修改或停止共享数据库。"""

import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import time


ROOT = Path(__file__).resolve().parents[2] / ".runtime" / "acceptance" / "ag08-knowledge-qa"
MYSQL_BIN = Path("C:/Users/caid0/.codex/worktrees/context-coreference/-Demo-master/.runtime/context-coreference/mysql-native/mysql-8.0.45-winx64/bin")
PORT = 19336


def initialize():
    """建立新实例并设置随机本地凭据；已有目录或端口直接拒绝，不接管旧进程。"""
    ROOT.mkdir(parents=True, exist_ok=True)
    data = ROOT / "mysql-data"
    private = ROOT / "mysql-private.json"
    if data.exists() or private.exists():
        raise RuntimeError("任务数据库已存在，禁止重复初始化或隐式覆盖")
    # 端口探测只连接本机；已有监听即停止，不能把共享服务误认作新实例。
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            raise RuntimeError("候选端口已有服务，停止创建")
    exe = MYSQL_BIN / "mysqld.exe"
    if not exe.is_file():
        raise RuntimeError("已记录的MySQL运行时不可用")
    with (ROOT / "mysql-initialize.log").open("xb") as output:
        result = subprocess.run([str(exe), "--no-defaults", "--initialize-insecure", f"--datadir={data}"], stdout=output, stderr=subprocess.STDOUT, timeout=90)
    if result.returncode:
        raise RuntimeError("私有初始化失败，日志已保留")
    password = secrets.token_hex(24)
    private.write_text(json.dumps({"port": PORT, "username": "root", "password": password, "spring_database": "fandazi_ai", "agent_database": "dianping_intent"}), encoding="utf-8")
    bootstrap = ROOT / "mysql-bootstrap-private.sql"
    # 禁用名称解析后TCP来源为127.0.0.1，必须显式建立该本地账号；启动文件不打印且仅位于忽略目录。
    bootstrap.write_text(bootstrap_sql(password), encoding="utf-8")
    # 不继承全局my.ini；绑定本机并关闭名称解析，限制测试实例缓存大小，避免影响其它任务。
    with (ROOT / "mysql-server.log").open("xb") as output:
        process = subprocess.Popen([str(exe), "--no-defaults", f"--datadir={data}", f"--port={PORT}", "--bind-address=127.0.0.1", "--mysqlx=0", "--skip-name-resolve", f"--init-file={bootstrap}", "--innodb-buffer-pool-size=67108864", "--console"], stdout=output, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    identity = {"pid": process.pid, "executable": str(exe), "datadir": str(data), "port": PORT, "createdAt": time.time()}
    (ROOT / "mysql-process.json").write_text(json.dumps(identity, indent=2), encoding="utf-8")
    # 启动后仅向本任务端口发送一次初始化SQL；凭据不进入命令行和日志输出。
    for attempt in range(60):
        if process.poll() is not None:
            raise RuntimeError("私有MySQL提前退出，保留进程身份和日志")
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", PORT)) == 0:
                break
        time.sleep(0.5)
    else:
        raise RuntimeError("私有MySQL未在截止时间内就绪，需按记录核查自有进程")
    environment = os.environ.copy()
    environment["MYSQL_PWD"] = password
    result = subprocess.run([str(MYSQL_BIN / "mysql.exe"), "--no-defaults", "--protocol=TCP", "--host=127.0.0.1", f"--port={PORT}", "--user=root", "--batch", "--skip-column-names", "-e", "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME IN ('fandazi_ai','dianping_intent')"], env=environment, capture_output=True, timeout=20)
    # 不输出SQL或原始认证错误正文，失败时仅存退出码供定位，避免凭据意外进入共享证据。
    (ROOT / "mysql-bootstrap-result.json").write_text(json.dumps({"exitCode": result.returncode, "databases": ["fandazi_ai", "dianping_intent"]}), encoding="utf-8")
    if result.returncode:
        raise RuntimeError("私有数据库设置失败，停止后续业务前置")
    print(json.dumps({"ready": True, "port": PORT, "pid": process.pid}))


def bootstrap_sql(password):
    """只生成本机隔离库的初始化语句；密码由token_hex产生，调用方不得打印返回值。"""
    return "\n".join([
        f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';",
        f"CREATE USER IF NOT EXISTS 'root'@'127.0.0.1' IDENTIFIED BY '{password}';",
        "GRANT ALL PRIVILEGES ON *.* TO 'root'@'127.0.0.1' WITH GRANT OPTION;",
        "CREATE DATABASE IF NOT EXISTS fandazi_ai CHARACTER SET utf8mb4;",
        "CREATE DATABASE IF NOT EXISTS dianping_intent CHARACTER SET utf8mb4;",
    ]) + "\n"


if __name__ == "__main__":
    initialize()
