"""同步模型传输的累计截止适配，供 HTTPX / TypeSafe 所用的 HTTPX2 连接池装配。

请求级钩子只能设置单次读写超时，持续滴流仍可能无限续期。本模块在每次实际网络
读写前重新取同一请求的剩余时间，连接复用时读取当前线程上下文而不缓存旧请求期限。
只包装客户端自己拥有的网络后端，不修改第三方全局类、不关闭其他请求的连接池。
"""
import time
from httpcore import ReadTimeout
from httpcore2 import ReadTimeout as ReadTimeout2
from service.request_deadline import current_deadline


def _remaining(original):
    """无请求作用域保留原超时；有作用域只缩短，过期直接拒绝下一次网络操作。"""
    deadline = current_deadline()
    if deadline is None:
        return original
    left = deadline.remaining()
    return left if original is None else min(left, original)


class DeadlineStream:
    """为一条真实连接代理网络流；动态期限来自当前使用者，不与连接生命周期绑定。"""
    def __init__(self, stream):
        """保存原库流对象；本包装器不创建线程、后台计时器或额外重试。"""
        self.stream = stream

    def read(self, max_bytes, timeout=None):
        """同一套接字分段等待读取，及时观察取消；不重新发送HTTP，不重置原读取或总期限。"""
        deadline=current_deadline()
        if deadline is None:return self.stream.read(max_bytes,timeout=timeout)
        operation_end=time.monotonic()+_remaining(timeout)
        while True:
            # Windows带超时的recv可能先等待select，跨线程shutdown不能保证唤醒它。
            # 每100ms回到检查点，仅接着读原套接字，绝不重发已可能提交的请求。
            left=min(deadline.remaining(),operation_end-time.monotonic())
            if left<=0:raise ReadTimeout('原读取期限已过')
            try:
                data=self.stream.read(max_bytes,timeout=min(.1,left))
            except (ReadTimeout,ReadTimeout2):
                deadline.remaining()
                if time.monotonic()>=operation_end:raise
                continue
            deadline.remaining()
            return data

    def write(self, buffer, timeout=None):
        """发送请求只使用当前余额；失败仍交原模型适配器，绝不自行重发。"""
        return self.stream.write(buffer, timeout=_remaining(timeout))

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        """代理隧道或直接 TLS 升级后继续包装新流，不能在握手后丢失累计截止。"""
        upgraded = self.stream.start_tls(ssl_context, server_hostname, timeout=_remaining(timeout))
        return DeadlineStream(upgraded)

    def close(self):
        """清理不受已过期期限阻止，原连接始终可以关闭。"""
        return self.stream.close()

    def get_extra_info(self, info):
        """原样转发连接复用所需的可读性、TLS 与套接字信息，不读取用户正文。"""
        return self.stream.get_extra_info(info)


class DeadlineBackend:
    """在连接池私有网络后端前添加余额检查；保留原代理、证书、套接字及连接限额。"""
    def __init__(self, backend):
        """仅在池开始使用前装配一次，原后端仍负责平台网络和异常映射。"""
        self.backend = backend

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        """TCP 建连使用剩余时间并包装返回流；不改变域名解析和目标地址。"""
        stream = self.backend.connect_tcp(host, port, timeout=_remaining(timeout),
                                          local_address=local_address, socket_options=socket_options)
        return DeadlineStream(stream)

    def connect_unix_socket(self, path, timeout=None, socket_options=None):
        """保留原平台 UNIX 套接字支持及拒绝行为，同时限制其连接余额。"""
        return DeadlineStream(self.backend.connect_unix_socket(path, timeout=_remaining(timeout), socket_options=socket_options))

    def sleep(self, seconds):
        """底层若有重试退避也不能超出余额；本适配不增加原有重试次数。"""
        self.backend.sleep(_remaining(seconds))
        _remaining(None)


def protect_sync_client(client):
    """在同步 HTTPX/HTTPX2 客户端使用前包装其自有池，返回原客户端。

这两个库没有公开的客户端级网络后端参数，因此在单一边界核验私有池结构；结构不符
明确拒绝装配，不能静默失去截止。根池与所有代理挂载池均检查，避免环境代理绕过。
"""
    transports = [client._transport, *client._mounts.values()]
    seen = set()
    for transport in transports:
        if transport is None or id(transport) in seen:
            continue
        seen.add(id(transport))
        pool = getattr(transport, '_pool', None)
        backend = getattr(pool, '_network_backend', None)
        if backend is None or not callable(getattr(backend, 'connect_tcp', None)):
            raise RuntimeError('同步模型传输版本不支持累计截止装配')
        if not isinstance(backend, DeadlineBackend):
            pool._network_backend = DeadlineBackend(backend)
    return client


def protect_typesafe_client(client):
    """包装 SDK 自己创建的同步客户端，保持其原超时、重试、代理与所有权不变。"""
    try:
        protect_sync_client(client._http_client)
        return client
    except BaseException:
        # 初始化失败时没有服务所有者接管，立即关闭本次新建资源后传播原异常。
        client.close()
        raise
