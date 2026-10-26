"""AG07-02.4 固定一次工具组合的预算与网络守卫，不分配其它阶段额度。"""
import socket
import threading
from contextlib import contextmanager


class ToolJourneyGate:
    """四个有序动作，唯一写只发一次；模拟丢响应后只能核原键。"""

    def __init__(self):
        """新对象仅用于已登记新轮；调用方须另以独占轮次文件防止进程重启重配额。"""
        self._sequence = ('write_lost', 'receipt', 'denied', 'receipt')
        self._next = 0
        self._failed = False
        self._lock = threading.Lock()

    def reserve(self, operation):
        """在发送前扣一次额度；未知结果不归还额度，非法次序不改变状态。"""
        with self._lock:
            if self._failed:
                raise ValueError('journey_failed')
            if self._next == len(self._sequence):
                raise ValueError('journey_exhausted')
            if operation != self._sequence[self._next]:
                raise ValueError('journey_order_mismatch')
            self._next += 1

    def fail(self, reason):
        """非预期错误关闭后续动作，不保留自动重试途径；reason不进入正文日志。"""
        with self._lock:
            self._failed = True

    def snapshot(self):
        """返回计数及完成状态，不含任何请求或敏感身份。"""
        with self._lock:
            return {'reserved': self._next, 'new_write_limit': 1,
                    'new_write_reserved': int(self._next > 0), 'model_sends': 0,
                    'finished': self._next == 4 and not self._failed}


def check_destination(address):
    """只有已登记 Spring 库与双服务端口可连；其它本机任务同样拒绝。"""
    if not isinstance(address, tuple) or len(address) != 2 or address[0] not in ('127.0.0.1', b'127.0.0.1') or address[1] not in (13372, 18073, 18074):
        raise ValueError('unregistered_network_destination')


@contextmanager
def local_network_only():
    """仅供独占测试进程；无域名解析/外网连接，finally恢复原socket方法。"""
    connect, connect_ex, getaddrinfo = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo
    def checked(sock, address):
        """真实建立连接前检查目标；不将拒绝替换成模拟成功。"""
        check_destination(address)
        return connect(sock, address)
    def checked_ex(sock, address):
        """覆盖非阻塞库入口，同步版本同样不绕过注册端口。"""
        check_destination(address)
        return connect_ex(sock, address)
    def checked_address(host, port, *args, **kwargs):
        """只有字面IPv4本机地址进入解析，不向系统DNS发外部查询。"""
        check_destination((host, port))
        return getaddrinfo(host, port, *args, **kwargs)
    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = checked, checked_ex, checked_address
    try:
        yield
    finally:
        socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, getaddrinfo
