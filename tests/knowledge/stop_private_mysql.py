"""按完整身份关闭 AG08 私有 MySQL r4，不接触共享实例或删除数据目录。"""

from __future__ import annotations

import json
from pathlib import Path
import socket

import psutil
import pymysql

from tests.knowledge.private_mysql import ROOT


def main(attempt: str = "r4") -> None:
    """核对端口、数据目录、程序和创建时刻后执行数据库原生 SHUTDOWN。"""

    if attempt != "r4":
        raise ValueError("未登记的 MySQL 停机轮次")
    target = ROOT / f"mysql-{attempt}-stop.json"
    if target.exists():
        raise RuntimeError("已有 MySQL 停机证据，禁止重复按旧 PID 操作")
    identity = json.loads(
        (ROOT / f"mysql-process-{attempt}.json").read_text(encoding="utf-8")
    )
    executable = Path(identity["executable"]).resolve()
    data = Path(identity["datadir"]).resolve()
    if not data.is_relative_to(ROOT.resolve()) or int(identity["port"]) != 19336:
        raise RuntimeError("MySQL 数据目录或端口不属于本任务")

    owned: list[psutil.Process] = []
    for row in identity.get("processes", []):
        process = psutil.Process(int(row["pid"]))
        command = process.cmdline()
        # 同时核对可执行文件、创建时间和 --datadir，防止 PID 复用或误停共享数据库。
        if (
            abs(process.create_time() - float(row["createTime"])) > 0.01
            or Path(process.exe()).resolve() != executable
            or not any(str(data).lower() in str(value).lower() for value in command)
        ):
            raise RuntimeError("MySQL 进程身份不匹配")
        owned.append(process)
    if not owned:
        raise RuntimeError("MySQL 身份记录没有可关闭进程")

    private = json.loads((ROOT / "mysql-private.json").read_text(encoding="utf-8"))
    connection = pymysql.connect(
        host="127.0.0.1",
        port=19336,
        user=private["username"],
        password=private["password"],
        connect_timeout=3,
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT @@datadir AS datadir, @@port AS port")
            server = cursor.fetchone()
            if Path(server["datadir"]).resolve() != data or int(server["port"]) != 19336:
                raise RuntimeError("运行中 MySQL 身份与登记不一致")
            cursor.execute("SHUTDOWN")
    except pymysql.err.OperationalError as error:
        # 正常 SHUTDOWN 可能先关闭连接；只有连接已实际收束时才接受该传输异常。
        if all(process.is_running() for process in owned):
            raise RuntimeError("MySQL SHUTDOWN 连接中断但进程仍存活") from error
    finally:
        connection.close()

    gone, alive = psutil.wait_procs(owned, timeout=30)
    with socket.socket() as probe:
        listening = probe.connect_ex(("127.0.0.1", 19336)) == 0
    record = {
        "stopped": [process.pid for process in gone],
        "remaining": [process.pid for process in alive],
        "port_released": not listening,
        "data_preserved": str(data),
    }
    target.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    if alive or listening:
        raise RuntimeError("私有 MySQL 未完全停止")
    print(json.dumps({"stopped": len(gone), "port_released": True}))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="按完整身份关闭 AG08 私有 MySQL")
    parser.add_argument("--attempt", default="r4")
    main(parser.parse_args().attempt)
