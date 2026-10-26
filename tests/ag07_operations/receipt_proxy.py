"""F01只读原执行键代理：固定127.0.0.1:18075至18073，六次读取，一次拒绝及恢复。

只用于独占有界演练，不在生产服务挂载；只读回执或固定订单详情，不记录JWT/请求正文。
"""
from http.server import BaseHTTPRequestHandler,HTTPServer
import re
import copy
import json
import threading
from urllib.parse import urlsplit,parse_qsl
import httpx


class ReceiptProxyGate:
    """保存冻结原回执路径及参数；失败不返还已消费的请求预算。"""
    def __init__(self,path,params,*,body=None):
        """只允许内部回执路径，参数由已存原请求生成，不能由网络请求扩展。"""
        reading=body is not None and path=='/internal/v2/tools/get_order_detail' and isinstance(body,dict)
        if not isinstance(path,str) or not (reading or body is None and re.fullmatch(r'/internal/v2/task-executions/[A-Za-z0-9_.:%-]+',path)):
            raise ValueError('invalid_receipt_path')
        if not isinstance(params,dict) or any(not isinstance(v,str) for v in params.values()):raise ValueError('invalid_receipt_params')
        self.path=path;self.params=dict(params);self.body=copy.deepcopy(body)
        self.sent=0;self.refusing=False;self.phase='baseline'

    def reserve(self,method,path,body=None):
        """完整对象及方法校验先于任何HTTP；重复查询键也拒绝。"""
        parsed=urlsplit(path);pairs=parse_qsl(parsed.query,keep_blank_values=True)
        if (method!=('POST' if self.body is not None else 'GET') or body!=self.body
                or parsed.scheme or parsed.netloc or parsed.fragment or parsed.path!=self.path
                or len(pairs)!=len(dict(pairs)) or dict(pairs)!=self.params or self.sent>=6):
            raise ValueError('receipt_proxy_scope_or_budget')
        self.sent+=1

    def inject(self):
        """一次切到拒绝模式；此时仍返回真实HTTP503，不生成伪权威业务结果。"""
        if self.phase!='baseline' or self.sent!=1:raise ValueError('receipt_proxy_fault_order')
        self.phase='fault';self.refusing=True

    def recover(self):
        """只恢复原固定后端，不重发此前失败的查询或业务。"""
        if self.phase!='fault':raise ValueError('receipt_proxy_recovery_order')
        self.phase='recovered';self.refusing=False


class ReceiptProxy:
    """单线程自有HTTPServer，固定端口；服务关闭只回收本对象创建的线程/连接池。"""
    def __init__(self,gate):
        """构造不监听；start前必须已核18075无占用和父进程网络白名单。"""
        self.gate=gate;self.server=None;self.thread=None;self.client=None;self.observations=[]

    def start(self):
        """独占绑定字面回环地址；每次后端读取2秒/64KiB，无重试、重定向或环境代理。"""
        if self.server is not None:raise ValueError('proxy_already_started')
        owner=self
        self.client=httpx.Client(timeout=2,trust_env=False,follow_redirects=False)
        class Handler(BaseHTTPRequestHandler):
            """固定只读代理，不持久保存敏感header/path；所有请求最长5秒读头。"""
            def setup(self):
                """限制每个自有连接读头期限，避免关闭时无限等待。"""
                super().setup();self.connection.settimeout(5)
            def log_message(self,*args):
                """默认访问日志含原执行键，禁止写入公开输出。"""
            def do_GET(self):
                """先核原对象；拒绝阶段不接后端，正常阶段只透传实际有界结果。"""
                self.transfer('GET',None)
            def do_POST(self):
                """仅允许冻结只读工具的完全相同正文；不转发新订单或任何任意写。"""
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=65536:raise ValueError('proxy_body_budget')
                    body=json.loads(self.rfile.read(length))
                except BaseException:
                    self.send_error(400);return
                self.transfer('POST',body)
            def transfer(self,method,payload):
                """完整方法/路径/正文先扣预算；转发目的地永远是登记的本机Spring。"""
                try:
                    owner.gate.reserve(method,self.path,payload)
                    if owner.gate.refusing:
                        status=503;body=b'{"diagnostic":"dependency_unavailable"}'
                    else:
                        with owner.client.stream(method,'http://127.0.0.1:18073'+self.path,json=payload,
                            headers={'Authorization':self.headers.get('Authorization','')}) as response:
                            data=bytearray()
                            for block in response.iter_bytes():
                                data.extend(block)
                                if len(data)>65536:raise ValueError('receipt_proxy_response_budget')
                            status=response.status_code;body=bytes(data)
                    owner.observations.append({'index':owner.gate.sent,'status':status,'forwarded':not owner.gate.refusing})
                except BaseException:
                    status=502;body=b'{"diagnostic":"proxy_failed"}'
                    owner.observations.append({'index':owner.gate.sent,'status':status,'failed':True})
                self.send_response(status);self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        try:
            self.server=HTTPServer(('127.0.0.1',18075),Handler)
            self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':.05},name='ag07-receipt-proxy')
            self.thread.start()
        except BaseException:
            self.client.close();raise

    def close(self):
        """正常shutdown/close/join自有资源；线程仍存活时返回失败而非假回收。"""
        if self.server is not None:self.server.shutdown();self.server.server_close()
        if self.thread is not None:self.thread.join(6)
        if self.client is not None:self.client.close()
        if self.thread is not None and self.thread.is_alive():raise TimeoutError('proxy_not_closed')
