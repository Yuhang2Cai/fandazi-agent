"""AG07单进程准入：鉴权之后申请，普通与控制独立，同步工作结束后才归还许可。

仅保护已接入的受信服务入口，不是分布式配额，也不证明生产并发容量。
不持久化账号、请求或业务内容；账号表有界，额度不足直接拒绝，不排队。
"""
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
import math
import threading
import time
import os


_CURRENT = ContextVar('ag07_admission', default=None)
_HTTP_OWNERS = ContextVar('ag07_admission_http_owners', default=None)


class AdmissionDenied(Exception):
    """准入拒绝携带固定HTTP状态与重试秒数，不包含账号或请求正文。"""
    def __init__(self, status_code, retry_after, reason):
        """限速用429，容量/维护用503；调用方只转换信封，不自动重试业务。"""
        super().__init__(reason)
        self.status_code = status_code
        self.retry_after = max(1, int(math.ceil(retry_after)))
        self.reason = reason


class AdmissionController:
    """锁内原子管理普通1、控制2及账号突发2/滑窗6每分钟；不使用后台线程。"""
    def __init__(self, *, enabled=False, clock=time.monotonic, max_accounts=4096):
        """由受信装配显式开启；clock仅用于单调时间，非法容量立即拒绝。"""
        if type(enabled) is not bool or type(max_accounts) is not int or max_accounts < 1:
            raise ValueError('invalid admission configuration')
        self.enabled = enabled
        self._clock = clock
        self._maximum = max_accounts
        self._lock = threading.Lock()
        self._accounts = {}
        self._ordinary = self._control = 0
        self._maintenance = False

    def acquire(self, scope_key, *, control=False):
        """输入必须已由调用方证明归属；拒绝无配额扣减，无数据库写入。"""
        if not isinstance(scope_key, str) or not scope_key or len(scope_key) > 256:
            raise ValueError('invalid admission scope')
        if type(control) is not bool:
            raise ValueError('invalid admission channel')
        with self._lock:
            # 控制仅用独立在途上限，不借用普通账号桶，饱和时仍能核查原键。
            if self.enabled:
                if not control and self._maintenance:
                    raise AdmissionDenied(503, 1, 'maintenance')
                count, maximum = (self._control, 2) if control else (self._ordinary, 1)
                if count >= maximum:
                    raise AdmissionDenied(503, 1, 'capacity')
                if not control:
                    self._debit(scope_key)
            if control:
                self._control += 1
            else:
                self._ordinary += 1
            return AdmissionLease(self, control)

    def _debit(self, key):
        """锁内先清理过期账号，再同时核突发桶与滑动分钟，成功才扣减。"""
        now = self._clock()
        if not math.isfinite(now):
            raise ValueError('invalid admission clock')
        # 仅删除已完全恢复且无一分钟历史的账号，不能清空正在限速的账号换额度。
        for old, row in list(self._accounts.items()):
            if now - row['last'] >= 60:
                del self._accounts[old]
        row = self._accounts.get(key)
        if row is None:
            if len(self._accounts) >= self._maximum:
                raise AdmissionDenied(503, 1, 'account_capacity')
            row = {'last': now, 'tokens': 2.0, 'times': deque()}
        if now < row['last']:
            raise ValueError('admission clock moved backwards')
        tokens = min(2.0, row['tokens'] + (now - row['last']) / 10.0)
        history = deque(t for t in row['times'] if now - t < 60)
        wait = max((1 - tokens) * 10, 60 - (now - history[0]) if len(history) >= 6 else 0)
        if wait > 0:
            raise AdmissionDenied(429, wait, 'account_rate')
        history.append(now)
        self._accounts[key] = {'last': now, 'tokens': tokens - 1, 'times': history}

    def _release(self, control):
        """仅由许可最后一个引用调用；不通过请求取消次数反复减计数。"""
        with self._lock:
            if control:
                self._control -= 1
            else:
                self._ordinary -= 1

    def set_maintenance(self, enabled):
        """受信本机维护切换；已受理工作与控制核查继续，不产生新业务执行。"""
        if type(enabled) is not bool:
            raise ValueError('invalid maintenance value')
        with self._lock:
            self._maintenance = enabled

    def snapshot(self):
        """只返回容量计数和开关，不泄露账号表；关闭保护仍报告实际在途。"""
        with self._lock:
            return dict(enabled=self.enabled, ordinary=self._ordinary, control=self._control,
                        maintenance=self._maintenance, accounts=len(self._accounts))


class AdmissionLease:
    """请求拥有一个引用；同步SDK可追加引用，最后引用结束才释放控制器额度。"""
    def __init__(self, controller, control):
        """仅由控制器创建，避免无准入凭空归还他人的额度。"""
        self._controller = controller
        self._control = control
        self._lock = threading.Lock()
        self._refs = 1
        self._closed = False
        self._token = None

    def close(self):
        """幂等归还请求所有权；仍运行的同步线程保留自己的引用。"""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._refs -= 1
            if self._refs == 0:
                self._controller._release(self._control)

    @contextmanager
    def bind(self):
        """绑定当前协程，to_thread复制上下文后仍能关联同一实际许可。"""
        token = _CURRENT.set(self)
        try:
            yield self
        finally:
            _CURRENT.reset(token)

    @contextmanager
    def retain(self):
        """线程实际开始前取得引用；若请求已退出则阻止迟到线程调用SDK。"""
        with self._lock:
            if self._closed:
                raise RuntimeError('admission lease closed')
            self._refs += 1
        try:
            yield
        finally:
            with self._lock:
                self._refs -= 1
                if self._refs == 0:
                    self._controller._release(self._control)

    async def __aenter__(self):
        """普通协程进入即绑定，不启动额外线程或业务请求。"""
        self._token = _CURRENT.set(self)
        return self

    async def __aexit__(self, *exc):
        """异常和取消均归还拥有者引用，且恢复上层上下文。"""
        try:
            self.close()
        finally:
            _CURRENT.reset(self._token)


@contextmanager
def retain_sync_work():
    """同步模型边界使用；未接入准入的历史离线消费者保持原行为。"""
    lease = _CURRENT.get()
    if lease is None:
        yield
    else:
        with lease.retain():
            yield


def configured_admission():
    """仅接受部署环境的显式开关；不读取用户输入，不从内存余量猜保护设置。"""
    value = os.getenv('AG07_ADMISSION_ENABLED', 'false')
    if value not in {'true', 'false'}:
        raise ValueError('invalid admission enabled flag')
    return AdmissionController(enabled=value == 'true')


@contextmanager
def http_admission_scope():
    """ASGI全请求拥有许可，覆盖响应发送/未开始迭代/异常/断线所有退出路径。"""
    owners = []
    owner_token = _HTTP_OWNERS.set(owners)
    lease_token = _CURRENT.set(None)
    try:
        yield
    finally:
        for lease in owners:
            lease.close()
        _CURRENT.reset(lease_token)
        _HTTP_OWNERS.reset(owner_token)


def admit_http(controller, scope_key, *, control=False):
    """路由完成只读归属校验后调用；错误保留现有detail信封及Retry-After。"""
    from fastapi import HTTPException
    owners = _HTTP_OWNERS.get()
    if owners is None or owners:
        raise RuntimeError('admission requires one HTTP owner')
    try:
        lease = controller.acquire(scope_key, control=control)
    except AdmissionDenied as error:
        from service.telemetry import emit_admission_rejection
        emit_admission_rejection(error.status_code)
        raise HTTPException(error.status_code, '请求暂未受理，请稍后重试',
                            headers={'Retry-After': str(error.retry_after)}) from error
    owners.append(lease)
    # ASGI外层负责恢复，不在短路由返回时关闭仍在发送的流。
    _CURRENT.set(lease)
    return lease
