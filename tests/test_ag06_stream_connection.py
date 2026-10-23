"""AG06入站流连接回归：真实ASGI/TCP验证每个NDJSON响应结束后关闭自己的连接。

只使用明确合成分类器，不调用模型和Spring，不把本测试当真实业务验收。
普通JSON仍复用连接，修复不得扩散成全局禁用连接池。
"""
import socket
import threading
import time
import uuid

import httpx
import uvicorn
from fastapi.testclient import TestClient

from service.app import create_app
from service.engine import RunEngine
from tests.test_agent_service_api import Classifier,MemoryStore,events,send


def application():
    """显式注入无外部依赖的问候引擎；身份使用本例随机密钥，只在内存签发合成JWT。"""
    secret=uuid.uuid4().hex*2
    engine=RunEngine(Classifier('greeting'),None,None,MemoryStore())
    return create_app(engine=engine,internal_secret=secret),secret


def test_ndjson_connection_closes_without_disabling_json_keepalive():
    """流关闭意图必须在HTTP头中明确，普通管理JSON不能继承该头而破坏原连接复用。"""
    app,secret=application()
    with TestClient(app) as client:
        response=send(client,secret,'你好');output=events(response)
        assert output[-1]['status']=='succeeded'
        assert response.headers.get('connection','').lower()=='close','NDJSON不能把即将关闭的连接留给JDK旧保活缓存复用'
        assert 'connection' not in client.get('/internal/v2/health').headers


def test_http2_stream_does_not_receive_http1_connection_header():
    """HTTP/2以流结束管理复用，不允许HTTP/1逐跳头；局部修复不能扩散到其他传输协议。"""
    app,secret=application()
    async def http2(scope,receive,send_response):
        """明确模拟ASGI服务器声明HTTP/2，正文和身份仍走真实应用校验。"""
        if scope['type']=='http':scope={**scope,'http_version':'2'}
        await app(scope,receive,send_response)
    with TestClient(http2) as client:
        response=send(client,secret,'你好')
        assert events(response)[-1]['status']=='succeeded' and 'connection' not in response.headers


def test_real_tcp_stream_connections_are_distinct_but_health_reuses():
    """用真实源端口证明流响应不被复用，健康JSON保持同端口；不能只靠MockTransport宣称连接行为。"""
    app,secret=application();received=[]
    async def observed(scope,receive,send_response):
        """仅记录本机合成请求路径与源端口，不记录头、JWT或原始正文。"""
        if scope['type']=='http':received.append((scope['path'],scope['client'][1]))
        await app(scope,receive,send_response)
    listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(128)
    port=listener.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(observed,host='127.0.0.1',port=port,log_level='error',lifespan='on'))
    thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+8
        while not server.started and thread.is_alive() and time.monotonic()<deadline:time.sleep(.01)
        assert server.started,'本机真实ASGI服务未就绪'
        with httpx.Client(base_url='http://127.0.0.1:'+str(port),timeout=4,trust_env=False) as client:
            for _ in range(2):assert client.get('/internal/v2/health').status_code==200
            assert received[-1][1]==received[-2][1],'普通JSON连接应继续复用'
            for _ in range(2):
                response=send(client,secret,'你好',run='tcp-'+str(uuid.uuid4()))
                assert events(response)[-1]['status']=='succeeded'
                assert response.headers.get('connection','').lower()=='close','真实响应缺少明确关闭头'
            stream_ports=[client_port for path,client_port in received if path=='/internal/v2/agent/runs']
            assert len(stream_ports)==2 and len(set(stream_ports))==2,'两个流请求复用了应关闭的TCP连接'
    finally:
        server.should_exit=True;thread.join(timeout=8);listener.close()
        assert not thread.is_alive(),'本任务ASGI线程未收束'
