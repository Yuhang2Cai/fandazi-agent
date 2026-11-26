"""本任务Agent有限就绪等待与进程身份留存；只访问固定本机健康端点，不发业务请求。"""
import json
import time
import psutil
import httpx
from tests.knowledge.private_mysql import ROOT


def main(attempt):
    """最多60秒等待已启动实例健康；失败单独保存，不用固定休眠猜测服务已经启动。"""
    # r29-r34 均只探测健康端点，不提前消费正式留出题。
    if attempt not in {'r10','r11','r12','r13','r14','r15','r16','r17','r18','r19','r20','r21','r22','r23','r24','r25','r26','r27','r28','r29','r30','r31','r32','r33','r34'}:raise ValueError('未登记候选')
    identity=json.loads((ROOT/('agent-process-'+attempt+'.json')).read_text('utf-8'))
    process=psutil.Process(identity['pid'])
    if abs(process.create_time()-identity['create_time'])>.01:raise RuntimeError('启动进程身份已变化')
    started=time.monotonic();observations=[];ready=False
    with httpx.Client(trust_env=False,timeout=2) as client:
        while time.monotonic()-started<60:
            try:
                response=client.get('http://127.0.0.1:19391/internal/v2/health')
                observations.append(dict(http=response.status_code));ready=response.status_code==200
            except httpx.HTTPError as error:observations.append(dict(error=type(error).__name__))
            if ready:break
            time.sleep(1)
    with (ROOT/('agent-ready-'+attempt+'.json')).open('x',encoding='utf-8') as stream:
        json.dump(dict(ready=ready,elapsed_seconds=time.monotonic()-started,observations=observations),stream,indent=2)
    if not ready:raise RuntimeError('私有Agent未在保护期就绪')
    rows=[dict(pid=p.pid,create_time=p.create_time(),exe=p.exe(),cwd=p.cwd(),cmdline=p.cmdline()) for p in [process,*process.children(recursive=True)]]
    with (ROOT/('agent-process-'+attempt+'-observed.json')).open('x',encoding='utf-8') as stream:json.dump(rows,stream,indent=2)
    print(json.dumps(dict(ready=True,observed_processes=len(rows))))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='有限等待私有Agent并保存真实身份')
    parser.add_argument('--attempt',required=True)
    main(parser.parse_args().attempt)
