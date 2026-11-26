"""公开NDJSON及有界交付：保留事件契约/序号，内部数据、生产完成和请求所有权分开。

EventChannel只负责当前HTTP连接的缓冲/结束，不推断业务完成或回滚；WorkLifecycle
在应用关池前停止新受理并取消本应用请求，同步线程的真实收束仍由资源创建者负责。
"""


# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import observed
import asyncio
from contextlib import asynccontextmanager
import json
import uuid


class EventChannel:
    """单生产者/单消费者的有界字节通道，完成信号不占数据容量、不依赖结束哨兵。"""
    def __init__(self,capacity=64):
        """capacity只来自可信配置/压力夹具；非法或超过64时在创建网络流之前拒绝。"""
        if type(capacity) is not int or not 0<capacity<=64:raise ValueError('事件容量必须为1至64的整数')
        self._queue=asyncio.Queue(maxsize=capacity);self.finished=asyncio.Event()
        self._aborted=False;self._peak=0;self._put_waiters=0

    @property
    def maxsize(self):
        """返回实际条数上限，便于应用内部核查，不能由请求或模型调整。"""
        return self._queue.maxsize

    def qsize(self):
        """返回当前待交付条数，不读取/输出任何事件内容。"""
        return self._queue.qsize()

    @property
    def stats(self):
        """只返回安全资源计数；不暴露事件正文、身份、凭据或执行结果。"""
        return {'capacity':self.maxsize,'queued':self.qsize(),'peak':self._peak,'put_waiters':self._put_waiters}

    async def put(self,data):
        """在有效连接上等待空间；完成/断线后拒绝迟到事件，取消原样传播而不重放业务。"""
        if not isinstance(data,bytes):raise TypeError('事件通道只接受序列化字节')
        if self.finished.is_set():raise asyncio.CancelledError
        waiting=self._queue.full()
        if waiting:self._put_waiters+=1
        try:
            await self._queue.put(data)
            # abort会清空并唤醒等候put；恢复后必须再核断线，不能把迟到条目留给已结束消费者。
            if self._aborted:
                self._discard();raise asyncio.CancelledError
            self._peak=max(self._peak,self.qsize())
        finally:
            if waiting:self._put_waiters-=1

    def finish(self):
        """仅标记生产结束；同步无阻塞，即使数据满也不会等待消费者来放哨兵。"""
        self.finished.set()

    def _discard(self):
        """仅断线时释放不可交付的内存数据，正常完成必须继续逐项交付至队列空。"""
        while not self._queue.empty():self._queue.get_nowait()

    def abort(self):
        """断线不承诺交付余项；先标停止、释放缓冲，调用者随后取消生产协程。"""
        self._aborted=True;self.finish();self._discard()

    async def events(self):
        """按FIFO交付至完成且空；取消时清理自身的两个等待任务，不遗留get拿走后续数据。"""
        while True:
            if not self._queue.empty():
                yield self._queue.get_nowait();continue
            if self.finished.is_set():return
            data=asyncio.create_task(self._queue.get());done=asyncio.create_task(self.finished.wait())
            try:
                await asyncio.wait((data,done),return_when=asyncio.FIRST_COMPLETED)
                # 同轮既有数据又完成时优先交数据；get取走条目和Task完成之间没有额外await。
                if data.done():yield data.result()
            finally:
                for task in (data,done):
                    if not task.done():task.cancel()
                await asyncio.gather(data,done,return_exceptions=True)


class WorkLifecycle:
    """应用实例拥有的HTTP请求集合；关闭只处理登记请求，不取消其他任务或假装同步线程已停。"""
    def __init__(self):
        """构造不启动后台任务；兼容显式注入应用未进入lifespan时的既有测试入口。"""
        self._requests=set();self._closed=False;self._close_task=None;self._peak=0

    @property
    def accepting(self):
        """关闭标记在第一个await前生效，停止接收新HTTP工作。"""
        return not self._closed

    @property
    def stats(self):
        """暴露当前/峰值请求数，不保存scope、正文或请求对象。"""
        return {'active':len(self._requests),'peak':self._peak}

    @asynccontextmanager
    async def request(self):
        """原子检查受理并登记当前ASGI任务，退出时删除引用；关闭后的调用明确拒绝。"""
        if self._closed:raise RuntimeError('应用正在关闭')
        task=asyncio.current_task()
        self._requests.add(task);self._peak=max(self._peak,len(self._requests))
        try:yield
        finally:self._requests.discard(task)

    async def _drain(self):
        """只取消本应用未结束的HTTP任务；流的finally负责继续取消并收束自己的生产者。"""
        tasks=tuple(self._requests)
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)

    async def aclose(self):
        """幂等停止受理并等待请求真实退出；外部取消等待不取消正在进行的清理。"""
        if self._close_task is None:
            self._closed=True;self._close_task=asyncio.create_task(self._drain())
        await asyncio.shield(self._close_task)


def make_event(request,contracts,sequence,kind,payload,status='running',plan_id=None):
    """按可信请求构造唯一事件；任务协议补全taskContext，先验证再进入持久完成回执。"""
    event=dict(schemaVersion=request.schema_version,eventId=str(uuid.uuid4()),eventType=kind,runId=request.run_id,traceId=request.trace_id,sequence=sequence,status=status,payload=payload)
    if plan_id is not None:event['planId']=plan_id
    if request.schema_version in {'2.2','2.3'}:
        fence=request.context['taskAdmission']['fence'];event['taskContext']={key:fence[key] for key in ('conversationTaskId','turnId','taskVersion','focusVersion','executionGeneration')}
    contracts.event(event);return event


class EventStream:
    """对所有工作流使用同一事件格式和发送前契约检查。"""

    def __init__(self, request, contracts, queue):
        """绑定当前身份和异步队列，不允许模型修改 runId、traceId 或 eventId。"""
        self.request, self.contracts, self.queue = request, contracts, queue
        self.sequence = 0

    @observed("stream.enqueue")
    async def emit(self, kind, payload, status="running", plan_id=None,task_event=None):
        """验证后发送一行事件；确认凭证只能留在私有状态，不能出现在公开载荷。"""
        # 事件版本来自已验证的内部请求，卡片和工具仍使用各自独立的 1.1 契约。
        event=task_event if task_event is not None else make_event(self.request,self.contracts,self.sequence,kind,payload,status,plan_id)
        # 补交成功后发送原事件身份，不能重建eventId造成事件去重失效。
        if event['runId']!=self.request.run_id or event['traceId']!=self.request.trace_id or event['sequence']!=self.sequence:raise ValueError('公开事件身份或顺序无效')
        if task_event is not None:self.contracts.event(event)
        self.sequence += 1
        # MySQL JSON可能重排对象键；持久任务协议固定顺序保证同一事件回放字节稳定，旧版原序列化保持。
        await self.queue.put((json.dumps(event, ensure_ascii=False, allow_nan=False,sort_keys=self.request.schema_version in {'2.2','2.3'}) + "\n").encode("utf-8"))
