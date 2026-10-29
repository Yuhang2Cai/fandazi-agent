"""AG08累计截止传输边界：真实本机HTTP头/正文滴流、代理挂载池、连接复用与SDK装配。

全部请求只去随机本机端口；接口响应为测试字节，不宣称模型语义或公网可用性通过。
"""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import httpx2
import pytest

from service.request_deadline import deadline_scope, RequestDeadlineExceeded
from service.sync_deadline import DeadlineBackend, protect_sync_client, protect_typesafe_client


@pytest.fixture
def local_stream():
    """为每例创建独立HTTP服务，服务器端故障最多发送1.6秒，退出始终回收监听。"""
    class Handler(BaseHTTPRequestHandler):
        """慢头、慢正文和快速响应三个路径可分辨不同阶段的累计截止。"""
        protocol_version = 'HTTP/1.1'

        def do_GET(self):
            """没有访问真实供应商或业务工具；代理模式也只由本机服务接收绝对URL。"""
            try:
                if self.path.endswith('/headers'):
                    self.connection.sendall(b'HTTP/1.1 200 OK\r\nX-Drip: ')
                    for _ in range(40):
                        self.connection.sendall(b'x'); time.sleep(.04)
                    self.connection.sendall(b'\r\nContent-Length: 2\r\n\r\nok')
                else:
                    slow = self.path.endswith('/body')
                    self.send_response(200); self.send_header('Content-Length', '40' if slow else '2'); self.end_headers()
                    if slow:
                        for _ in range(40):
                            self.wfile.write(b'x'); self.wfile.flush(); time.sleep(.04)
                    else:
                        self.wfile.write(b'ok'); self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def log_message(self, *_):
            """不输出逐请求日志；测试只保存成功/失败断言及本机阶段计数。"""

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    worker = threading.Thread(target=lambda:server.serve_forever(poll_interval=.01), daemon=True); worker.start()
    try:
        yield 'http://127.0.0.1:' + str(server.server_port)
    finally:
        server.shutdown(); server.server_close(); worker.join(timeout=2)


@pytest.mark.parametrize('library', [httpx, httpx2])
@pytest.mark.parametrize('part', ['headers', 'body'])
@pytest.mark.parametrize('proxy', [False, True])
def test_total_deadline_covers_headers_body_proxy_and_next_user(local_stream, library, part, proxy):
    """八种真实TCP组合均应拒绝持续滴流；随后同客户端的新作用域还能正常发送，不能串期限。"""
    with protect_sync_client(library.Client(timeout=2, trust_env=False, proxy=local_stream if proxy else None)) as client:
        target = 'http://synthetic.invalid' if proxy else local_stream
        # 先完成一次请求形成可复用连接，再验证截止在复用路径同样有效。
        with deadline_scope(1):
            assert client.get(target+'/fast').text == 'ok'
        started=time.monotonic(); error=None
        with deadline_scope(.2):
            try:
                client.get(target+'/'+part)
            except Exception as observed:
                error=observed
        assert isinstance(error,(library.ReadTimeout,RequestDeadlineExceeded)) and time.monotonic()-started<.65
        with deadline_scope(1):
            assert client.get(target+'/fast').text == 'ok'


def test_actual_typesafe_client_keeps_configuration_and_protects_owned_pools(local_stream, monkeypatch):
    """真实SDK内部池及代理保持原装配，只增加累计截止；API Key使用不可用的合成值。"""
    from typesafe_sdk import TypeSafeClient
    monkeypatch.setenv('NO_PROXY','127.0.0.1')
    with protect_typesafe_client(TypeSafeClient(api_key='synthetic',base_url=local_stream,timeout=2)) as sdk:
        transports=[sdk._http_client._transport,*sdk._http_client._mounts.values()]
        assert all(isinstance(item._pool._network_backend,DeadlineBackend) for item in transports if item is not None)
        started=time.monotonic()
        with deadline_scope(.2), pytest.raises((httpx2.ReadTimeout,RequestDeadlineExceeded)):
            sdk._http_client.get(local_stream+'/body')
        assert time.monotonic()-started<.65


def test_unknown_pool_shape_is_rejected_instead_of_silently_unbounded():
    """依赖升级破坏所需网络接口时明确阻止装配，不能悄悄退回不受截止约束的连接。"""
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200))) as client:
        with pytest.raises(RuntimeError,match='不支持累计截止'):
            protect_sync_client(client)


@pytest.mark.parametrize('library', [httpx, httpx2])
def test_concurrent_deadlines_do_not_close_other_users_connection(local_stream, library):
    """短期限结束仅回收自身连接；同池另一线程的长请求必须完整返回，不被全池关闭伤及。"""
    from concurrent.futures import ThreadPoolExecutor
    barrier=threading.Barrier(2)
    with protect_sync_client(library.Client(timeout=3,trust_env=False)) as client:
        def invoke(seconds):
            """各线程独立建立真实请求上下文；不把连接第一次使用者的期限保存在流里。"""
            barrier.wait(timeout=2)
            with deadline_scope(seconds):
                try:
                    return client.get(local_stream+'/body').text
                except (library.ReadTimeout,RequestDeadlineExceeded):
                    return 'deadline'
        with ThreadPoolExecutor(max_workers=2) as workers:
            short=workers.submit(invoke,.2); long=workers.submit(invoke,3)
            assert short.result(timeout=2)=='deadline'
            assert long.result(timeout=4)=='x'*40
        assert not client.is_closed
