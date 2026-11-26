"""AG08候选切换：核验任务内JAR、进程创建时间和命令后，仅停止本任务登记的Spring。"""

import hashlib
import json
from pathlib import Path
import socket
import psutil
from tests.knowledge.private_mysql import ROOT


def main(attempt="r3"):
    """关闭指定已登记候选，不操作Agent、MySQL或其它Java进程；旧快照和日志均保留。"""
    # r19-r24 都须以 JAR 摘要和进程创建时间核验后才允许停止，不能接管未知服务。
    if attempt not in {"r3","r4","r5","r6","r7","r8","r9","r10","r11","r12","r13","r14","r15","r16","r17","r18","r19","r20","r21","r22","r23","r24"}:raise ValueError("未登记的停机轮次")
    target=ROOT/("spring-"+attempt+"-stop.json")
    if target.exists():raise RuntimeError("已有停机记录，不能重复按旧PID操作")
    identity=json.loads((ROOT/("spring-process-"+attempt+".json")).read_text("utf-8"))
    jar=Path(identity["jar"]).resolve()
    if not jar.is_relative_to(ROOT.resolve()):raise RuntimeError("JAR不属于本任务")
    process=psutil.Process(identity["pid"])
    # 同时核对磁盘文件和运行命令，防止PID复用、路径替换或误停另一个任务。
    if (abs(process.create_time()-identity["createdAt"])>0.01
            or Path(process.exe()).resolve()!=Path(identity["executable"]).resolve()
            or str(jar).lower() not in [str(Path(value).resolve()).lower() for value in process.cmdline() if value.endswith(".jar")]
            or hashlib.sha256(jar.read_bytes()).hexdigest()!=identity["jarSha256"]):
        raise RuntimeError("Spring身份核验失败")
    process.terminate()
    process.wait(timeout=20)
    with socket.socket() as probe:listening=probe.connect_ex(("127.0.0.1",19380))==0
    record=dict(pid=identity["pid"],created_at=identity["createdAt"],jar_sha256=identity["jarSha256"],port_released=not listening)
    target.write_text(json.dumps(record,indent=2),"utf-8")
    if listening:raise RuntimeError("端口未释放，停止切换")
    print(json.dumps(record))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="按完整进程身份停止本任务候选")
    parser.add_argument("--attempt",default="r3")
    main(parser.parse_args().attempt)
