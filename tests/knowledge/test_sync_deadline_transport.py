"""同步模型真实 TCP 滴流反例：每次读取都及时但整体超过截止，不能靠分段超时续命。

本机合成 HTTP 服务只验证传输边界，不替代供应商模型质量验收，也不修改共享代理。
"""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


def test_heavy_sync_client_stops_continuous_body_at_total_deadline(monkeypatch):
    """生产重型分类客户端收到持续小块响应时，应按共同期限终止而非读完整个慢正文。"""
    from node.base_node.intentRouterNode import _build_heavy_http_client
    from service.request_deadline import deadline_scope, RequestDeadlineExceeded

    class Drip(BaseHTTPRequestHandler):
        """在随机本机端口发送有效 HTTP，每 40ms 一字节，完整响应约 1.6 秒。"""
        def do_GET(self):
            """声明完整长度后持续发送，连接被客户端关闭属于本用例期望的资源回收。"""
            self.send_response(200)
            self.send_header('Content-Length', '40')
            self.end_headers()
            try:
                for _ in range(40):
                    self.wfile.write(b'x'); self.wfile.flush(); time.sleep(.04)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def log_message(self, *_):
            """合成端点不输出请求地址，断言和 pytest 日志已经保存本轮实际结果。"""

    monkeypatch.delenv('MODEL_HTTP_PROXY', raising=False)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Drip)
    worker = threading.Thread(target=server.serve_forever, daemon=True); worker.start()
    error = None
    try:
        with _build_heavy_http_client(True) as client, deadline_scope(.2):
            # 客户端在服务启动时创建；测量本次请求，不把证书加载耗时混入滴流期限。
            started = time.monotonic()
            try:
                client.get('http://127.0.0.1:' + str(server.server_port))
            except Exception as observed:
                error = observed
        elapsed = time.monotonic() - started
        import httpx
        assert isinstance(error,(httpx.ReadTimeout,RequestDeadlineExceeded)) and elapsed < .65, f'同步滴流未遵守总截止：elapsed={elapsed:.3f}, error={type(error).__name__}'
    finally:
        server.shutdown(); server.server_close(); worker.join(timeout=2)
