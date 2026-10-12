"""TL-08真实HTTP故障代理：只延迟或丢弃真实请求/回包，不生成产品成功结果。

依赖标准库HTTP服务与httpx，供本机合成进程故障验收使用；监听固定回环地址。
证据只记录方法、路径、状态、长度及SHA256，不保存鉴权头、原文或私有响应。
"""
from dataclasses import dataclass,field
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import socket
import threading
import time
from urllib.parse import urlsplit
import httpx


@dataclass
class FaultGate:
    """一次传输故障：命中后通知驱动，等待明确释放；超时关闭连接而不假定业务未提交。"""
    method:str
    path:str
    phase:str
    drop:bool=False
    reject_status:int|None=None
    reached:threading.Event=field(default_factory=threading.Event)
    release:threading.Event=field(default_factory=threading.Event)
    used:bool=False


class TaskFaultProxy:
    """单一受控上游代理；故障条件精确匹配路径/阶段，不模糊拦截其他任务。"""
    def __init__(self,upstream,port=0):
        """上游必须为回环HTTP服务；端口0由系统分配，不抢占既有任务端口。"""
        parsed=urlsplit(upstream)
        if parsed.scheme!='http' or parsed.hostname!='127.0.0.1' or parsed.username or parsed.password:
            raise ValueError('故障代理只允许本机明确上游')
        self.upstream=upstream.rstrip('/');self.gates=[];self.evidence=[];self.lock=threading.Lock()
        proxy=self
        class Handler(BaseHTTPRequestHandler):
            """转发器保留真实状态/正文；不向控制台打印请求头或完整请求。"""
            def log_message(self,*args):
                """禁用基础HTTP访问日志，避免把敏感查询参数扩散到公共输出。"""
                return
            def do_GET(self):
                """只读请求与写请求共用故障时序，绝不因故障重发。"""
                proxy.forward(self)
            def do_POST(self):
                """一次上游POST对应一次客户端POST，代理不实现重试。"""
                proxy.forward(self)
        self.server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
        self.server.daemon_threads=True;self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)

    @property
    def url(self):
        """返回实际监听地址，供明确受控测试环境装配。"""
        return 'http://127.0.0.1:'+str(self.server.server_port)

    def start(self):
        """开始接受真实HTTP请求；返回自身便于驱动生命周期管理。"""
        self.thread.start();return self

    def arm(self,method,path,phase,drop=False,reject_status=None):
        """登记单次精确故障；before_upstream用于预备后，after_upstream用于真实提交后。"""
        if phase not in {'before_upstream','after_upstream'}:raise ValueError('未知故障边界')
        if reject_status is not None and (phase!='before_upstream' or reject_status not in {400,403,409}):raise ValueError('仅允许明确失败的传输注入')
        gate=FaultGate(method,path,phase,drop,reject_status)
        with self.lock:self.gates.append(gate)
        return gate

    def boundary(self,handler,phase):
        """首次匹配独占闸门；等待不持数据库锁，释放后只继续本次传输或丢回包。"""
        path=urlsplit(handler.path).path
        with self.lock:
            gate=next((g for g in self.gates if not g.used and (g.method,g.path,g.phase)==(handler.command,path,phase)),None)
            if gate is not None:gate.used=True
        if gate is None:return False
        gate.reached.set()
        if not gate.release.wait(90):return True
        if gate.reject_status is not None:
            # 这是明确记录的失败注入，不是产品ACK或成功业务回包；产品协调器仍须按真实停稳证据退出。
            handler.send_response(gate.reject_status);handler.send_header('Content-Length','0');handler.end_headers();return True
        return gate.drop

    def forward(self,handler):
        """读入一次请求→真实上游→安全摘要→可控回包；连接错误不能返回伪200。"""
        try:
            length=int(handler.headers.get('Content-Length','0'))
            if length<0 or length>2_000_000:raise ValueError('请求长度无效')
            body=handler.rfile.read(length)
            if self.boundary(handler,'before_upstream'):return
            headers={k:v for k,v in handler.headers.items() if k.lower() not in {'host','connection','content-length','transfer-encoding'}}
            with httpx.Client(timeout=75,trust_env=False) as client:
                response=client.request(handler.command,self.upstream+handler.path,content=body,headers=headers)
            # 先记录真实上游响应，再开放故障边界；驱动需另外查数据库，不能仅凭200推断提交。
            with self.lock:self.evidence.append(dict(method=handler.command,path=urlsplit(handler.path).path,
                status=response.status_code,bytes=len(response.content),sha256=hashlib.sha256(response.content).hexdigest(),time=time.time()))
            if self.boundary(handler,'after_upstream'):return
            handler.send_response(response.status_code)
            handler.send_header('Content-Type',response.headers.get('content-type','application/json'))
            handler.send_header('Content-Length',str(len(response.content)));handler.end_headers();handler.wfile.write(response.content)
        except (httpx.HTTPError,OSError,ValueError):
            # 故障只关闭传输；调用方必须核查原执行键，不能把断连解释成未执行。
            pass
        finally:
            handler.close_connection=True
            try:handler.connection.shutdown(socket.SHUT_RDWR)
            except OSError:pass

    def close(self):
        """释放所有本任务闸门后关闭监听，避免测试失败遗留阻塞线程。"""
        with self.lock:
            for gate in self.gates:gate.release.set()
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=5)
