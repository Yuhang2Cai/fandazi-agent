"""AG08 私有 Spring 就绪核验：按真实受保护 FAQ 入口验证监听，不猜测未公开的健康路径。"""
import json
import time
import httpx
import psutil
from tests.knowledge.private_mysql import ROOT


def main(attempt):
    """核对启动身份后有限等待；401仅证明鉴权链就绪，真实业务由后续登录与工具探针验证。"""
    # r19-r24 沿用受保护 FAQ 入口作就绪探针，不发正式知识问题。
    if attempt not in {'r16','r19','r20','r21','r22','r23','r24'}:raise ValueError('未登记轮次')
    identity=json.loads((ROOT/('spring-process-'+attempt+'.json')).read_text('utf-8'))
    process=psutil.Process(identity['pid'])
    if abs(process.create_time()-identity['createdAt'])>.01:raise RuntimeError('进程身份不符')
    observations=[];start=time.monotonic();ready=False
    with httpx.Client(trust_env=False,timeout=2) as client:
        while time.monotonic()-start<60:
            if not process.is_running():break
            try:
                response=client.get('http://127.0.0.1:19380/api/faqs')
                observations.append(dict(http=response.status_code));ready=response.status_code in {200,401}
                if ready:break
            except httpx.HTTPError as error:observations.append(dict(error_type=type(error).__name__))
            time.sleep(1)
    with (ROOT/('spring-ready-'+attempt+'.json')).open('x',encoding='utf-8') as stream:
        json.dump(dict(ready=ready,observations=observations,elapsed_seconds=time.monotonic()-start),stream,indent=2)
    print(json.dumps(dict(ready=ready)))
    if not ready:raise RuntimeError('Spring未在有限窗口就绪')


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='按自有身份只读核验就绪')
    parser.add_argument('--attempt',required=True)
    main(parser.parse_args().attempt)
