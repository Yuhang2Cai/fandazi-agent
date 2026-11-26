"""AG06只读网络调度：限制每run/全局在途与等待，状态应用仍由调用者串行完成。

operation只能是已校验的只读网络操作，不在许可中执行DB、事件入队或共享状态更新。
等候选择最早可执行票据，忙run不能堵住其他run；所有取消/超时都归还真实占用。
"""
import asyncio
from collections import deque
import math

from service.telemetry import recorder


class ReadonlyRejected(RuntimeError):
    """固定原因码的安全拒绝；不携带用户标识、URL、参数或底层异常正文。"""
    def __init__(self,reason):
        """reason为queue_full、queue_timeout或closed，调用方映射原依赖未完成语义。"""
        self.reason=reason;super().__init__(reason)


class _Ticket:
    """单个等候者只持内部scope键、Future和许可状态，不持请求正文或业务结果。"""
    def __init__(self,key):
        """在当前循环内创建唤醒信号；granted用于处理授予与取消同时发生的竞态。"""
        self.key=key;self.future=asyncio.get_running_loop().create_future();self.granted=False


class ReadonlyScheduler:
    """服务实例共享有界调度器；许可仅覆盖可取消的异步只读网络。"""
    def __init__(self,per_run_limit=3,global_limit=16,max_waiters=64,queue_timeout=5):
        """校验正整数限额与有限等待；构造不绑定网络，不启动后台轮询线程。"""
        if any(type(v) is not int or v<=0 for v in (per_run_limit,global_limit,max_waiters)):
            raise ValueError('只读限额必须为正整数')
        if type(queue_timeout) not in (int,float) or not math.isfinite(queue_timeout) or queue_timeout<=0:
            raise ValueError('只读等候期限必须为有限正数')
        self.per_run_limit=per_run_limit;self.global_limit=global_limit
        self.max_waiters=max_waiters;self.queue_timeout=queue_timeout
        self._active=0;self._runs={};self._waiting=deque();self._operations=set()
        self._peak=0;self._run_peak=0;self._closed=False;self._close_task=None
        self._idle=asyncio.Event();self._idle.set()

    @property
    def stats(self):
        """只暴露安全计数，不把run键或身份写入遥测和公共响应。"""
        return {'active':self._active,'waiting':len(self._waiting),'active_runs':len(self._runs),
            'peak_active':self._peak,'peak_per_run':self._run_peak}

    def _available(self,key):
        """只在同一事件循环内判断名额，判断到授予之间无await。"""
        return self._active<self.global_limit and self._runs.get(key,0)<self.per_run_limit

    def _grant(self,ticket):
        """先记真实许可再唤醒；即使接收者立刻取消，也能根据granted准确归还。"""
        ticket.granted=True;self._active+=1;self._runs[ticket.key]=self._runs.get(ticket.key,0)+1
        self._peak=max(self._peak,self._active);self._run_peak=max(self._run_peak,self._runs[ticket.key])
        self._idle.clear();ticket.future.set_result(None)

    def _dispatch(self):
        """依票据顺序选最早可运行项；跳过被每run上限阻塞者，避免单scope占满等待队列饿死其他人。"""
        if self._closed:return
        for ticket in tuple(self._waiting):
            if ticket.future.cancelled():self._waiting.remove(ticket);continue
            if self._available(ticket.key):self._waiting.remove(ticket);self._grant(ticket)

    def _release(self,ticket):
        """最后一次真实网络结束才归还名额；历史run计数归零就删除，避免长期增长。"""
        self._active-=1;remaining=self._runs[ticket.key]-1
        if remaining:self._runs[ticket.key]=remaining
        else:self._runs.pop(ticket.key)
        if self._active==0:self._idle.set()
        self._dispatch()

    async def run(self,run_key,operation,*,remaining_seconds=None):
        """等候至多5秒或原剩余预算，运行一次operation；拒绝/取消不重放、不伪造空结果。"""
        if self._closed:raise ReadonlyRejected('closed')
        hash(run_key)
        wait=self.queue_timeout
        if remaining_seconds is not None:
            if type(remaining_seconds) not in (int,float) or not math.isfinite(remaining_seconds):raise ValueError('原剩余预算非法')
            wait=min(wait,remaining_seconds)
        if wait<=0:raise ReadonlyRejected('queue_timeout')
        ticket=_Ticket(run_key);self._dispatch()
        # 立即可执行的调用不占等候队列；已有可执行票据总是先获许可。
        if self._available(run_key):self._grant(ticket)
        else:
            if len(self._waiting)>=self.max_waiters:raise ReadonlyRejected('queue_full')
            self._waiting.append(ticket)
        try:
            with recorder.span('read.queue') as span:
                span.count('waiting',len(self._waiting))
                try:
                    async with asyncio.timeout(wait):await asyncio.shield(ticket.future)
                except TimeoutError as error:raise ReadonlyRejected('queue_timeout') from error
            if self._closed:raise ReadonlyRejected('closed')
            # 网络任务单独归调度器所有，关闭只取消这些读取，不取消其他写入或模型线程。
            task=asyncio.create_task(operation());self._operations.add(task)
            try:return await task
            finally:self._operations.discard(task)
        finally:
            if ticket.granted:self._release(ticket)
            else:
                if ticket in self._waiting:self._waiting.remove(ticket)
                if not ticket.future.done():ticket.future.cancel()

    async def _close(self):
        """先拒绝排队并取消自有网络，再等真实许可归零，之后owner才能关闭HTTP连接池。"""
        while self._waiting:
            ticket=self._waiting.popleft()
            if not ticket.future.done():ticket.future.set_exception(ReadonlyRejected('closed'))
        tasks=tuple(self._operations)
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await self._idle.wait()

    async def aclose(self):
        """幂等停止接收，调用方取消等待不取消清理；不发出任何新的业务或模型调用。"""
        if self._close_task is None:
            self._closed=True;self._close_task=asyncio.create_task(self._close())
        await asyncio.shield(self._close_task)
