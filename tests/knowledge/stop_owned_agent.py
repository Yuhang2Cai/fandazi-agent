"""AG08候选切换：只停止指定已观测私有Agent包装器与服务进程，原快照/证据不删除。"""

import json
from pathlib import Path
import socket
import psutil
from tests.knowledge.private_mysql import ROOT


def main(attempt='r3'):
    """先核对全部登记PID创建时间、目录、程序及命令，再逐个关闭；禁止按同名进程或进程树扩散。"""
    # 正式 r29-r34 与历史轮次使用同样的完整身份核验，任务结束时只释放本轮进程。
    if attempt not in {'r3','r4','r5','r6','r7','r8','r9','r10','r11','r12','r13','r14','r15','r16','r17','r18','r19','r20','r21','r22','r23','r24','r25','r26','r27','r28','r29','r30','r31','r32','r33','r34'}:raise ValueError('未登记的停机轮次')
    target=ROOT/('agent-'+attempt+'-stop.json')
    if target.exists():raise RuntimeError("已有停机证据，禁止重复按旧PID操作")
    identities=json.loads((ROOT/('agent-process-'+attempt+'-observed.json')).read_text("utf-8"))
    owned=[];skipped=[]
    for identity in identities:
        cwd=Path(identity["cwd"]).resolve()
        # Windows为无窗口Python创建的控制台辅助进程可能位于系统目录。
        # 它只作原始观测记录保留，不属于本脚本可终止的应用进程，不扩大终止范围到系统目录。
        if Path(identity["exe"]).name.lower()=="conhost.exe":
            skipped.append(dict(pid=identity["pid"],reason="系统控制台辅助进程不主动终止"))
            continue
        if not cwd.is_relative_to(ROOT.resolve()):raise RuntimeError("原进程目录不在本任务内")
        process=psutil.Process(identity["pid"])
        if (abs(process.create_time()-identity["create_time"])>0.01 or process.cmdline()!=identity["cmdline"]
                or Path(process.exe()).resolve()!=Path(identity["exe"]).resolve() or Path(process.cwd()).resolve()!=cwd):
            raise RuntimeError("Agent进程身份不匹配")
        owned.append(process)
    for process in owned:
        try:process.terminate()
        except psutil.NoSuchProcess:pass
    gone,alive=psutil.wait_procs(owned,timeout=20)
    with socket.socket() as probe:listening=probe.connect_ex(("127.0.0.1",19391))==0
    record=dict(stopped=[item.pid for item in gone],remaining=[item.pid for item in alive],skipped=skipped,port_released=not listening)
    target.write_text(json.dumps(record,indent=2),"utf-8")
    if alive or listening:raise RuntimeError("自有Agent未完全停止，禁止切换")
    print(json.dumps(record))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description='按完整身份停止指定私有Agent候选')
    parser.add_argument('--attempt',default='r3')
    main(parser.parse_args().attempt)
