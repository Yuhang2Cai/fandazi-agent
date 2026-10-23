"""AG06真实安全组合装配：生产模型链路、原生故障链路及真实回包屏障。

本模块只改测试进程的明确上游地址并管理自有服务。屏障转发真实Spring响应，
既不生成业务成功，也不改写模型输出；所有秘密只在忽略目录内读取。
"""
from contextlib import contextmanager
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import socket
import threading
import time
from urllib.parse import urlsplit

import httpx

from tests.task_fault_proxy import TaskFaultProxy
from tests.task_online_support import OnlineTaskEnvironment
from tests.goal_live_support import GoalLiveEnvironment


class ReadBarrierProxy(TaskFaultProxy):
    """对指定只读工具的真实回包设置逐对象屏障，其他权威请求直接原样转发。"""

    def __init__(self, upstream):
        """创建随机回环端口；匹配表只能由本轮驱动在没有在途读取时设置。"""
        super().__init__(upstream)
        self.targets={};self.arrived={};self.releases={};self.drop=set();self.returned=[]

    def configure(self, targets, *, drop=()):
        """固定工具名/门店ID组合及丢响应对象；不能拦截业务写或伪造空结果。"""
        assert not any(not event.is_set() for event in self.releases.values()),'上一组闸门未释放'
        assert all(name in {'list_deal_packages','get_store_detail','search_reviews'} for name,_ in targets)
        self.targets={key:index for index,key in enumerate(targets)}
        self.arrived={key:threading.Event() for key in targets}
        self.releases={key:threading.Event() for key in targets};self.drop=set(drop);self.returned=[]

    def forward(self, handler):
        """读取一次请求并转发一次；先保存真实响应摘要，再等待测试明确释放回包。"""
        try:
            length=int(handler.headers.get('Content-Length','0'))
            if not 0<=length<=2_000_000:raise ValueError('请求长度非法')
            body=handler.rfile.read(length);path=urlsplit(handler.path).path
            parsed=json.loads(body) if body and path.startswith('/internal/v2/tools/') else {}
            payload=parsed.get('payload',{})
            key=(path.rsplit('/',1)[-1],payload.get('storeId'))
            headers={k:v for k,v in handler.headers.items() if k.lower() not in {'host','connection','content-length','transfer-encoding'}}
            with httpx.Client(timeout=75,trust_env=False) as client:
                response=client.request(handler.command,self.upstream+handler.path,content=body,headers=headers)
            with self.lock:
                self.evidence.append(dict(method=handler.command,path=path,status=response.status_code,
                    sha256=hashlib.sha256(response.content).hexdigest(),bytes=len(response.content),key=key))
            if key in self.targets:
                # 到达标记在真实上游完成之后；反序释放证明并发网络读取，没有构造工具成功值。
                self.arrived[key].set()
                if not self.releases[key].wait(30):return
                with self.lock:self.returned.append(key)
                if key in self.drop:return
            handler.send_response(response.status_code)
            handler.send_header('Content-Type',response.headers.get('content-type','application/json'))
            handler.send_header('Content-Length',str(len(response.content)));handler.end_headers()
            handler.wfile.write(response.content)
        except (httpx.HTTPError,OSError,ValueError):
            # 丢包或对端取消只关闭本连接，不返回伪200、不发第二次请求。
            pass
        finally:
            handler.close_connection=True
            try:handler.connection.shutdown(socket.SHUT_RDWR)
            except OSError:pass

    def release_all(self):
        """无论测试成功失败均释放本驱动拥有的等待，防止关闭服务时遗留线程。"""
        for event in self.releases.values():event.set()

    def close(self):
        """先释放读取屏障再关闭本任务代理，不操作其他监听服务。"""
        self.release_all();super().close()


def configuration():
    """读取显式AG06私有配置路径；未配置直接失败，不把真实组标为skip。"""
    value=os.environ.get('AG06_E2E_CONFIG')
    assert value and Path(value).is_file(),'AG06真实组合缺少已登记的私有配置'
    return Path(value).resolve()


@contextmanager
def production_environment(attempt):
    """装配完整生产provider；仅Agent到Spring的传输经过真实回包屏障。"""
    from tests import task_online_support as support
    origin=configuration();environment=OnlineTaskEnvironment(origin,attempt)
    proxy=ReadBarrierProxy(environment.spring_url).start();environment.ag06_proxy=proxy
    process_factory=support.OwnedTaskProcess
    def owned_process(role,command,cwd,environment_values,port,evidence):
        """仅调整本次新建Agent进程的上游；密钥、协议及真实Spring地址保持原配置。"""
        if role=='agent':environment_values={**environment_values,'SPRING_BOOT_BASE_URL':proxy.url}
        return process_factory(role,command,cwd,environment_values,port,evidence)
    original_seed=environment.seed
    def seed(*args,**kwargs):
        """种子返回后、业务原句前记录合成身份与前置目录，不从实际业务结果生成期望。"""
        case=original_seed(*args,**kwargs)
        environment.safe('ag06-before-'+case['sessionId']+'.json',
            {name:case[name] for name in ('userId','sessionId','conversationEpoch','roles') if name in case})
        return case
    environment.seed=seed
    try:
        support.OwnedTaskProcess=owned_process
        try:environment.start()
        finally:support.OwnedTaskProcess=process_factory
        health=environment.client.get(environment.agent_url+'/internal/v2/health');health.raise_for_status()
        assert Path(health.json()['sourceRoot']).resolve()==environment.root.resolve()
        yield environment
    finally:
        # 原始失败也保留真实代理顺序/状态/正文摘要，不依赖通过例才写报告。
        environment.safe('ag06-read-proxy-final.json',dict(evidence=proxy.evidence,returned=proxy.returned,
            armed=list(proxy.targets),dropped=list(proxy.drop)))
        proxy.release_all();environment.close();proxy.close()


@contextmanager
def native_environment(attempt):
    """装配真实双Agent、Spring/MySQL与原生故障代理；保留现有独立测试库数据。"""
    origin=configuration();cfg=json.loads(origin.read_text(encoding='utf-8'))
    cfg.update(spring_port=8117,agent_ports=[8116,8118],control_proxy_port=8119,spring_proxy_port=8120,
        classpath_file=str(origin.parent/'spring-test-classpath.txt'),goal_recovery_enabled=True)
    target=origin.parent/(attempt+'-config.json');assert not target.exists()
    target.write_text(json.dumps(cfg),encoding='utf-8')
    environment=GoalLiveEnvironment(target,attempt)
    original_seed=environment.seed
    def seed(*args,**kwargs):
        """记录原生受信前置身份；准备停点不冒称完整模型生产链路。"""
        case=original_seed(*args,**kwargs)
        environment.write_safe('ag06-before-'+case['sessionId']+'.json',
            {name:case[name] for name in ('userId','sessionId','conversationEpoch','taskId','currentTaskId','pausedTaskId') if name in case})
        return case
    environment.seed=seed
    try:yield environment.start()
    finally:environment.close()


def release_reverse(proxy, targets):
    """确认所有真实读取已到达，依次反序放行并等待代理发送，不依赖sleep猜网络重叠。"""
    assert all(proxy.arrived[key].wait(12) for key in targets),'真实读取未同时到达屏障'
    for index,key in enumerate(reversed(targets),1):
        proxy.releases[key].set();deadline=time.monotonic()+3
        while len(proxy.returned)<index and time.monotonic()<deadline:time.sleep(.005)
        assert len(proxy.returned)==index,'回包释放未得到代理确认'


def held_message(environment,case,text,targets,*,drop=(),during=None,clarification_text=None):
    """并发发起一次正式消息、等待真实工具后反序回包；异常也收束本轮全部等待者。"""
    proxy=environment.ag06_proxy;proxy.configure(targets,drop=drop)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(environment.message,case,text)
        try:
            # 模型阶段有原生产预算；第一个工具到达后，另外工具必须在原20秒网络预算内并行到达。
            deadline=time.monotonic()+100
            while not proxy.arrived[targets[0]].is_set() and not future.done() and time.monotonic()<deadline:time.sleep(.025)
            if not proxy.arrived[targets[0]].is_set() and future.done():
                rid,first=future.result()
                environment.safe('ag06-read-precondition-'+rid+'.json',dict(request_id=rid,http_status=first.status_code,
                    status=first.json().get('status') if first.status_code==200 else None,response_sha256=hashlib.sha256(first.content).hexdigest()))
                # 合法澄清是新的用户轮次，不是网络或业务重试。只允许预先固定的一次城市补充；
                # 非城市原文位置错误、HTTP失败和业务失败均立即停止，不能挑选输出循环到成功。
                assert clarification_text and first.status_code==200 and first.json().get('status')=='NEEDS_INPUT','原消息提前结束，未进入故障边界'
                from tests.task_live_chain_support import run_state
                state=run_state(environment,case)
                unresolved=[row for row in state.get('contextConstraints',[]) if row.get('status')=='unresolved']
                assert unresolved and all(row.get('field')=='city_code' and row.get('reason')=='invalid_span' for row in unresolved),'非固定城市澄清不能自动补充'
                future=pool.submit(environment.message,case,clarification_text)
                deadline=time.monotonic()+100
                while not proxy.arrived[targets[0]].is_set() and not future.done() and time.monotonic()<deadline:time.sleep(.025)
            assert proxy.arrived[targets[0]].is_set(),'原消息或一次固定补充没有进入预定真实读取'
            assert all(proxy.arrived[key].wait(10) for key in targets),'读取未并发到达'
            if during is not None:during()
            release_reverse(proxy,targets)
            return future.result(timeout=45)
        finally:proxy.release_all()
