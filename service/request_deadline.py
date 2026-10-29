"""AG08请求总截止：可信内部JWT传递绝对期限，本机转换一次单调时钟，覆盖排队到流交付。

超时只取消本请求，绝不宣称业务写入回滚或自动重发。同步SDK线程可能尚在收束，仍由
原资源/准入所有权持有；发送钩子限制剩余网络等待，并拒绝期限后的新尝试。
"""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
import math
import os
import threading
import time
from fastapi import HTTPException
from starlette.responses import JSONResponse
from service.auth import verify

_CURRENT=ContextVar('ag08_request_deadline',default=None)
CLAIM='ag08DeadlineEpochMs'
"""仅受内部HS256签名保护的传输元数据；不新增公开协议或模型可写字段。"""


class RequestDeadlineExceeded(TimeoutError):
    """请求剩余时间已耗尽；调用方不得解释成业务未提交或自动重试授权。"""


class RequestDeadline:
    """保存一次确定的本机单调截止；墙钟只用于初始跨服务换算，后续不反复读墙钟。"""
    def __init__(self,seconds,epoch_ms=None,*,clock=time.monotonic,wall=time.time):
        """受信保护值须在0至120秒，内部期限只能缩短；非法类型和过期明确拒绝。"""
        if type(seconds) not in (int,float) or not math.isfinite(seconds) or not 0<seconds<=120:
            raise ValueError('请求截止配置必须在0至120秒内')
        if epoch_ms is not None:
            if type(epoch_ms) is not int or epoch_ms<=0:raise ValueError('内部请求截止格式无效')
            seconds=min(seconds,epoch_ms/1000-wall())
        if seconds<=0:raise RequestDeadlineExceeded('请求截止时间已过')
        self.clock=clock;self.ends_at=clock()+seconds
        # ContextVar复制到同步线程后仍引用同一请求对象；事件把取消状态传给阻塞读的检查点。
        self._cancelled=threading.Event()

    def remaining(self):
        """每个阶段使用同一余额；零余额不能被HTTP库解释为无限等待。"""
        if self._cancelled.is_set():raise RequestDeadlineExceeded('请求已取消，禁止继续网络操作')
        value=self.ends_at-self.clock()
        if value<=0:raise RequestDeadlineExceeded('请求截止时间已过')
        return value

    def cancel(self):
        """取消当前请求；同步读在检查点退出，由原库关闭自身连接，不关闭共享池或宣称回滚。"""
        self._cancelled.set()


def current_deadline():
    """返回当前协程/复制线程上下文中的截止，无HTTP作用域的离线消费者保持原上限。"""
    return _CURRENT.get()


@contextmanager
def deadline_scope(seconds,epoch_ms=None,*,clock=time.monotonic,wall=time.time):
    """嵌套入口复用原截止，不重置预算；退出恢复上层上下文，隔离并发用户。"""
    previous=_CURRENT.get()
    value=previous or RequestDeadline(seconds,epoch_ms,clock=clock,wall=wall)
    value.remaining();token=_CURRENT.set(value)
    try:yield value
    finally:_CURRENT.reset(token)


def limit_http_timeout(request):
    """发送前收紧当前请求的连接/读写/池等待；不修改共享客户端，也不读取正文或凭据。"""
    value=current_deadline()
    if value is None:return
    remaining=value.remaining();original=request.extensions.get('timeout',{})
    request.extensions['timeout']={key:min(original[key],remaining) if original.get(key) is not None else remaining
        for key in ('connect','read','write','pool')}


async def limit_async_http_timeout(request):
    """异步HTTPX发送钩子与同步版本同一规则，不额外调度或发起网络。"""
    limit_http_timeout(request)


class RequestDeadlineMiddleware:
    """只保护业务运行与受理解释，控制/健康/补偿仍保留各自预算，不被聊天占用拖住。"""
    def __init__(self,app,*,secret=None,seconds=None):
        """配置属于应用实例；缺少上游期限的旧内部客户端使用本机保护值。"""
        self.app=app;self.secret=secret
        self.seconds=float(os.getenv('AG08_REQUEST_BUDGET_SECONDS','120')) if seconds is None else seconds
        RequestDeadline(self.seconds)

    async def __call__(self,scope,receive,send):
        """鉴权之后使用签名截止；未发头返回504，已发流只终止半流，不伪造成功事件。"""
        if scope['type']!='http' or scope.get('method')!='POST' or scope.get('path') not in {
                '/internal/v2/agent/runs','/internal/v2/agent/task-inputs/interpret'}:
            return await self.app(scope,receive,send)
        headers=dict(scope.get('headers',[]));started=False;finished=False
        disconnected=asyncio.Event()
        async def tracked_send(message):
            """只记录响应阶段用于合法ASGI收尾；所有正文仍交原流生产者和权限门控。"""
            nonlocal started,finished
            # 已断开的客户端不再接收成功/失败字节；取消不代表任何业务写入已回滚。
            if disconnected.is_set():return
            await send(message)
            if message['type']=='http.response.start':started=True
            if message['type']=='http.response.body' and not message.get('more_body',False):finished=True
        timer=None
        try:
            claims=verify(headers.get(b'authorization',b'').decode('latin1'),
                self.secret if self.secret is not None else os.getenv('AGENT_INTERNAL_TOKEN',''))
            # 只将签名传输字段的格式错误映射成401；业务ValueError必须沿原异常边界传播。
            epoch=claims.get(CLAIM)
            if epoch is not None and (type(epoch) is not int or epoch<=0):raise HTTPException(401,'内部截止格式无效')
            with deadline_scope(self.seconds,claims.get(CLAIM)) as deadline:
                # timeout取消整个ASGI调用；原流finally负责取消/等待生产者，不把后台工作遗留到GC。
                timer=asyncio.timeout(deadline.remaining())
                async with timer:
                    # ASGI只有receive会通知断连。JSON解释入口读完正文后不再receive，
                    # 流入口在发响应头前也尚未启动流监听，因此由本层统一接收并有界转发。
                    # 队列最多保留一个原始消息，避免额外整包缓存；下游仍读取原正文和断连事件。
                    incoming=asyncio.Queue(maxsize=1)
                    async def receive_messages():
                        """唯一读取底层receive的协程，防止和StreamingResponse竞争消费断连信号。"""
                        while True:
                            message=await receive()
                            if message['type']=='http.disconnect':disconnected.set()
                            await incoming.put(message)
                            if message['type']=='http.disconnect':return
                    receiver=asyncio.create_task(receive_messages())
                    work=asyncio.create_task(self.app(scope,incoming.get,tracked_send))
                    watcher=asyncio.create_task(disconnected.wait())
                    try:
                        completed,_=await asyncio.wait({work,watcher,receiver},return_when=asyncio.FIRST_COMPLETED)
                        # 工作先结束时原样传播领域异常；断连先到则只取消该请求的工作。
                        # 外层总截止也进入同一个finally，不留下接收器或额外取消监听。
                        if receiver in completed:receiver.result()
                        if work in completed:await work
                    finally:
                        # 响应前断连、接收失败、外层取消和总截止均要通知同步线程。
                        # 正常完成不打断已归还池的连接；同步占用仍由原资源所有者核对归零。
                        if disconnected.is_set() or not work.done() or work.cancelled() or (receiver.done() and not receiver.cancelled() and receiver.exception()):
                            deadline.cancel()
                        for child in (work,receiver,watcher):
                            if not child.done():child.cancel()
                        await asyncio.gather(work,receiver,watcher,return_exceptions=True)
        except HTTPException as error:
            if started:raise
            await JSONResponse({'detail':error.detail},status_code=error.status_code)(scope,receive,send)
        except TimeoutError as error:
            if not isinstance(error,RequestDeadlineExceeded) and (timer is None or not timer.expired()):raise
            if disconnected.is_set():return
            if not started:
                await JSONResponse({'detail':'请求处理已到截止时间，请核查原请求结果'},status_code=504)(scope,receive,send)
            elif not finished:
                await send({'type':'http.response.body','body':b'','more_body':False})
