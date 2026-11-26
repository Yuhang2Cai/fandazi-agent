"""AG07-04有界驱动组件：固定八动作、最多三在途，仅访问登记的自有双服务/双库。

本模块不自行启动服务。轮目录独占由调用器负责；额度在发送前消费，失败后不可重试。
"""
from contextlib import contextmanager
import socket
import threading


def owner_count_sql(table):
    """固定真实表的账号归属路径；运行表通过任务外键归属，不能假设每表都有user_id。"""
    direct = {'agent_sessions','agent_task_turns','confirmation_grants','agent_tool_executions',
              'group_buy_orders','refund_requests','complaint_tickets'}
    if table in direct:
        return 'SELECT COUNT(*) AS n FROM '+table+' WHERE user_id=%s'
    if table=='agent_task_runs':
        return ('SELECT COUNT(*) AS n FROM agent_task_runs r JOIN agent_conversation_tasks t '
                'ON t.conversation_task_id=r.conversation_task_id WHERE t.user_id=%s')
    raise ValueError('unregistered_count_table')


class AdmissionJourney:
    """有界正确性探针，不产生性能统计、不授权业务工具或模型调用。"""
    sequence = ('held', 'busy', 'receipt', 'foreign', 'agent_busy', 'accepted', 'rate', 'receipt_end')

    def __init__(self):
        """单轮计数只在内存；外层必须使用不可复用目录防止重启获得新额度。"""
        self._lock = threading.Lock()
        self._next = self._active = self._peak = 0
        self._failed = False

    @contextmanager
    def sending(self, action):
        """先核次序和并发后扣额度；异常锁死后续动作，未知结果不返还已消费次数。"""
        with self._lock:
            if self._failed or self._next >= len(self.sequence):
                raise ValueError('journey_closed')
            if self.sequence[self._next] != action or self._active >= 3:
                raise ValueError('journey_order_or_concurrency')
            self._next += 1
            self._active += 1
            self._peak = max(self._peak, self._active)
        try:
            yield
        except BaseException:
            with self._lock:
                self._failed = True
            raise
        finally:
            with self._lock:
                self._active -= 1

    def snapshot(self):
        """只返回实际计数；完整通过还必须核HTTP、持久回读和清理证据。"""
        with self._lock:
            return dict(sent=self._next, active=self._active, peak=self._peak,
                        failed=self._failed, model_sends=0, performance_runs=0)


def destination(address):
    """拒绝外网、其他本机任务和未登记端口；只有字面回环地址可解析。"""
    if (not isinstance(address, tuple) or len(address) != 2
            or address[0] not in ('127.0.0.1', b'127.0.0.1')
            or address[1] not in (13371, 13372, 18073, 18074)):
        raise ValueError('unregistered_destination')


@contextmanager
def local_only():
    """独占测试进程内封闭socket入口；finally恢复原函数，不改变系统网络。"""
    old = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo
    def connect(sock, address):
        """同步连接建立前检查登记范围。"""
        destination(address)
        return old[0](sock, address)
    def connect_ex(sock, address):
        """非阻塞连接与同步连接使用相同拒绝边界。"""
        destination(address)
        return old[1](sock, address)
    def resolve(host, port, *args, **kwargs):
        """禁用非登记域名解析，避免模型端点在握手前就产生网络请求。"""
        destination((host, port))
        return old[2](host, port, *args, **kwargs)
    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, resolve
    try:
        yield
    finally:
        socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = old
