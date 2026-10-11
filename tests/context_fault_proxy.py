"""CC-10本机传输故障验收代理：转发真实Spring工具，不伪造业务成功。

仅显式启动于127.0.0.1:8073；控制文件限定合成账户、会话、工具及一次故障。
写响应丢失模式先完整收到真实Spring结果，再关闭连接，使Agent面对真实传输失败。
审计只保存动作身份和执行键摘要，绝不保存JWT、参数正文或确认凭证。
"""
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import os
import socket
import threading
import httpx


class FaultServer(ThreadingHTTPServer):
    """维护本任务控制文件及串行审计锁，不共享其他测试或服务的故障状态。"""
    def __init__(self, control, audit):
        """参数均为忽略目录绝对路径；仅接受本机请求，实际业务固定转发8083。"""
        self.control = Path(control).resolve()
        self.audit = Path(audit).resolve()
        self.lock = threading.Lock()
        super().__init__(('127.0.0.1', 8073), FaultHandler)


class FaultHandler(BaseHTTPRequestHandler):
    """只转发白名单工具POST，按匹配的合成scope消费一次故障。"""
    def log_message(self, *args):
        """禁用通用请求日志，防止第三方异常带出认证头或请求原文。"""
        return

    def do_POST(self):
        """校验路径与合成身份后转发；丢失响应绝不取消已提交的真实业务事务。"""
        from service.contracts import Contracts
        name = self.path.removeprefix('/internal/v1/tools/')
        if not self.path.startswith('/internal/v1/tools/') or name not in Contracts().by_name:
            self.send_error(404)
            return
        body = self.rfile.read(int(self.headers.get('Content-Length', '0')))
        request = json.loads(body)
        # 一次性控制只匹配本轮合成账户的指定会话，其他请求始终透明转发。
        mode = None
        with self.server.lock:
            control = json.loads(self.server.control.read_text(encoding='utf-8'))
            if (control.get('armed') and control.get('owner') == request.get('userId')
                    and control.get('session') == request.get('sessionId') and control.get('tool') == name):
                mode = control['mode']
                assert mode in {'drop_after_commit', 'fail_before_read'}
                control['armed'] = False
                self.server.control.write_text(json.dumps(control), encoding='utf-8')
        record = {key: request.get(key) for key in ('userId', 'sessionId', 'runId', 'traceId', 'taskId', 'actionVersion')}
        record.update(tool=name, mode=mode, execution_key_hash=hashlib.sha256(request['idempotencyKey'].encode()).hexdigest())
        if mode == 'fail_before_read':
            # 只读故障发生在真实转发前，不能用于冒充写操作已经失败或成功。
            assert name not in {'create_group_buy_order', 'pay_mock_order', 'request_refund', 'submit_complaint'}
            payload = json.dumps(dict(schemaVersion='1.1', ok=False, data={}, error=dict(code='DEPENDENCY_UNAVAILABLE',
                message='本任务一次性只读传输故障', retryable=True)), ensure_ascii=False).encode()
            status = 503
            record.update(forwarded=False, upstream_status=None)
        else:
            with httpx.Client(trust_env=False, timeout=30) as client:
                response = client.post('http://127.0.0.1:8083' + self.path, content=body,
                    headers={'Authorization': self.headers.get('Authorization', ''), 'Content-Type': 'application/json'})
            payload, status = response.content, response.status_code
            record.update(forwarded=True, upstream_status=status, upstream_ok=response.json().get('ok'))
        with self.server.lock:
            with self.server.audit.open('a', encoding='utf-8') as output:
                output.write(json.dumps(record, ensure_ascii=False) + '\n')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        if mode == 'drop_after_commit':
            # 真实业务已经返回，故意截断约定长度的响应；客户端必须标不确定且不能自动重发。
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_RDWR)
            self.connection.close()
            return
        self.wfile.write(payload)


if __name__ == '__main__':
    # 控制与审计由显式启动者提供，默认运行不会创建故障或访问任何业务服务。
    server = FaultServer(os.environ['CONTEXT_FAULT_CONTROL'], os.environ['CONTEXT_FAULT_AUDIT'])
    server.serve_forever()
