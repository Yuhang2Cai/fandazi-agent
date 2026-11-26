"""AG08自有基线停机：先核验PID完整身份并保留旧JAR，再只关闭19380/19391的本任务进程。"""

import hashlib
import json
import shutil
from pathlib import Path
import socket
import psutil
from tests.knowledge.private_mysql import ROOT


def main():
    """一次性关闭已登记的基线，不访问MySQL进程，不重用陈旧PID，不终止其它工作树。"""
    output=ROOT/"baseline-services-stop-r1.json"
    if output.exists():raise RuntimeError("已有停机证据，禁止按历史PID再次执行")
    spring=json.loads((ROOT/"spring-process.json").read_text("utf-8"))
    agents=json.loads((ROOT/"agent-process-r2-observed.json").read_text("utf-8"))
    process=psutil.Process(spring["pid"])
    expected_jar=Path(spring["jar"]).resolve()
    if Path(process.exe()).resolve()!=Path(spring["executable"]).resolve() or abs(process.create_time()-spring["createdAt"])>2:
        raise RuntimeError("Spring进程身份不匹配")
    if str(expected_jar).lower() not in [str(Path(arg).resolve()).lower() for arg in process.cmdline() if arg.endswith(".jar")]:
        raise RuntimeError("Spring执行的JAR不匹配")
    if hashlib.sha256(expected_jar.read_bytes()).hexdigest()!=spring["jarSha256"]:
        raise RuntimeError("基线JAR已经变化，不能作为原证据备份")
    owned=[process]
    for identity in agents:
        current=psutil.Process(identity["pid"])
        if abs(current.create_time()-identity["create_time"])>.01 or current.cmdline()!=identity["cmdline"] or Path(current.cwd()).resolve()!=Path(identity["cwd"]).resolve() or Path(current.exe()).resolve()!=Path(identity["exe"]).resolve():
            raise RuntimeError("Agent进程身份不匹配")
        owned.append(current)
    backup=ROOT/"baseline-spring-r1.jar"
    if backup.exists():raise RuntimeError("已有基线JAR备份，不覆盖")
    shutil.copyfile(expected_jar,backup)
    record=dict(processes=[dict(pid=item.pid,create_time=item.create_time()) for item in owned],jar_sha256=spring["jarSha256"],ports={})
    # 全部身份先核验再开始关闭；Windows仅终止显式登记的闲置基线，不杀进程树或同名服务。
    for item in owned:
        try:item.terminate()
        except psutil.NoSuchProcess:pass
    gone,alive=psutil.wait_procs(owned,timeout=15)
    record["remaining_owned_pids"]=[item.pid for item in alive]
    for port in (19380,19391):
        with socket.socket() as probe:record["ports"][str(port)]=dict(listening=probe.connect_ex(("127.0.0.1",port))==0)
    output.write_text(json.dumps(record,indent=2),"utf-8")
    if alive or any(value["listening"] for value in record["ports"].values()):raise RuntimeError("自有服务未完全退出，停止构建切换")
    print(json.dumps(dict(stopped=len(gone),ports=record["ports"])))


if __name__=="__main__":
    main()
