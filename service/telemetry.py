"""AG06 安全阶段观测：仅记录受控时长和计数，不保存正文、身份凭证或业务参数。

本模块由调用边界使用，观测接收器失效不影响路由、工具、事务或异常传播。
进程内父跨度使用 ContextVar 隔离协程；各进程时间必须独立汇总，不能直接相减。
"""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
import asyncio
import copy
import hashlib
import functools
import inspect
import json
import math
import os
from pathlib import Path
import threading
import time
import uuid

STAGES=frozenset({
    "input.total","run.total","route.local","model.decision","model.fallback",
    "model.task","model.extract","model.plan","model.reply","tool.http","authority.http",
    "snapshot.copy","snapshot.project","snapshot.serialize","snapshot.db",
    "context.append","read.queue","stream.enqueue",
})
"""固定阶段目录，阻止调用方把用户正文误当动态标签写入观测。"""
COUNTERS=frozenset({"model_calls","tool_calls","bytes","copies","queue_peak","waiting","connections"})
"""仅允许数值型安全计数；业务对象、JWT和原始响应不能作为额外字段进入。"""
_PARENT=ContextVar("ag06_parent_span",default=None)
_TRACE=ContextVar("ag06_trace_key",default=None)
_FILE_LOCK=threading.Lock()
# 应用在请求入口绑定自有sink，协程与to_thread继承作用域；其他应用不能被全局覆盖。
_OPERATIONS=ContextVar("ag07_operations",default=None)


@contextmanager
def operations_scope(runtime):
    """临时绑定当前应用的安全观测接收器，退出恢复原作用域；不创建线程或文件。"""
    token=_OPERATIONS.set(runtime)
    try:
        yield
    finally:
        _OPERATIONS.reset(token)


def _emit_operations(runtime, record):
    """把原AG06安全记录适配到AG07，不改原记录、计数分母或异常传播。"""
    if runtime is None:
        return
    try:
        from operations.events import make_event
        fields=dict(runtime['fields'])
        fields.update(stage=record['stage'],spanId=record['span_id'],parentSpanId=record['parent_id'],
                      traceKey=record['trace_key'],durationMs=record['duration_ms'],
                      status=record['status'],usage=record['usage'])
        runtime['sink'].offer(make_event('stage',fields))
    except Exception:
        # 观测元信息失效不能吞原异常；非法事件交由sink计丢弃，不记录异常正文。
        try:runtime['sink'].offer({'eventType':'invalid'})
        except Exception:pass

def _number(value):
    """判断计数是否为有限非负数；布尔值不属于有效读数。"""
    return type(value) in (int,float) and math.isfinite(value) and value>=0

class Span:
    """维护一个进程内跨度，只暴露受控计数和供应商实际提供的usage。"""

    def __init__(self,stage,trace_key=None,parent_id=None):
        """绑定固定阶段、摘要关联键与父跨度；不持有请求对象或模型正文。"""
        self.stage=stage
        self.span_id=uuid.uuid4().hex
        self.parent_id=parent_id
        self.trace_key=hashlib.sha256(str(trace_key).encode("utf-8")).hexdigest()[:24] if trace_key else None
        self.counters={}
        self.usage=None

    def count(self,name,amount=1):
        """累加白名单安全读数；非法字段或数值直接忽略，绝不改变业务异常。"""
        if name in COUNTERS and _number(amount):
            self.counters[name]=self.counters.get(name,0)+amount

    def model_usage(self,value):
        """登记一次实际模型调用；缺失usage保留None，不能伪造零消耗。"""
        self.count("model_calls")
        if not isinstance(value,dict):
            return
        # 只接收供应商协议中的计数字段，忽略正文与可能扩展的供应商私有字段。
        accepted={key:value[key] for key in ("prompt_tokens","completion_tokens","total_tokens")
                  if key in value and type(value[key]) is int and value[key]>=0}
        self.usage=accepted or None

class Recorder:
    """为同步或异步调用提供同步轻量跨度，输出失败不会阻塞业务。"""

    def __init__(self,sink=None,clock=time.perf_counter_ns):
        """注入安全接收器与单调时钟；sink为空时不采样时间或写日志。"""
        self.sink=sink
        self.clock=clock

    @contextmanager
    def span(self,stage,trace_key=None,parent_id=None):
        """围绕业务块记录时间，原业务异常原样上抛，遥测异常全部隔离。"""
        parent=parent_id or _PARENT.get()
        span=Span(stage,trace_key,parent)
        if trace_key is None:
            # 子阶段继承已经摘要的根追踪键，不能再次哈希导致同一请求无法关联。
            span.trace_key=_TRACE.get()
        # 未开启或阶段非法时只提供无副作用计数容器，避免诊断配置影响业务。
        runtime=_OPERATIONS.get()
        if (self.sink is None and runtime is None) or stage not in STAGES:
            yield span
            return
        try:
            start=self.clock()
        except Exception:
            yield span
            return
        token=_PARENT.set(span.span_id)
        trace_token=_TRACE.set(span.trace_key)
        status="ok"
        try:
            yield span
        except BaseException as error:
            status="cancelled" if isinstance(error,asyncio.CancelledError) else "error"
            raise
        finally:
            _PARENT.reset(token)
            _TRACE.reset(trace_token)
            try:
                end=self.clock()
                # 时钟错误不构造伪零耗时；该条无效观测直接丢弃，主业务照常完成。
                # finally中不能return，否则contextmanager会把原业务异常误认为已处理。
                if _number(start) and _number(end) and end>=start:
                    record={
                        "process_id":str(os.getpid()),"stage":span.stage,"span_id":span.span_id,
                        "parent_id":span.parent_id,"trace_key":span.trace_key,
                        "start_ns":start,"end_ns":end,"duration_ms":(end-start)/1_000_000,
                        "status":status,"counters":dict(span.counters),"usage":span.usage,
                    }
                    # 两个接收器独立隔离，旧诊断输出失败不阻止新版观测，也不改变旧格式。
                    if self.sink is not None:
                        try:self.sink(record)
                        except Exception:pass
                    _emit_operations(runtime,record)
            except Exception:
                # 接收器可能是磁盘、测试回调或已关闭管道；都不能改变业务返回和错误。
                pass

def _configured_sink():
    """从受信服务环境取得本地诊断目标；未配置即关闭，不接受HTTP或聊天字段。"""
    value=os.getenv("AG06_TELEMETRY_PATH")
    if not value:
        return None
    # 每个服务进程独立文件，避免Windows跨进程追加导致JSON行相互覆盖。
    path=Path(value.replace("{pid}",str(os.getpid())))
    if not path.is_absolute():
        return None
    def append(record):
        """跨线程串行追加一条白名单JSON，文件只包含观测器自行构造的字段。"""
        path.parent.mkdir(parents=True,exist_ok=True)
        encoded=json.dumps(record,ensure_ascii=True,allow_nan=False)+"\n"
        with _FILE_LOCK:
            with path.open("a",encoding="utf-8",newline="\n") as target:
                target.write(encoded)
    return append

recorder=Recorder(sink=_configured_sink())
"""应用级观测器仅共享无用户状态的接收器，模型和业务结果不缓存在这里。"""

def observed(stage,*,trace_argument=None):
    """透明装饰同步或异步业务边界，只读取指定参数的追踪ID，不记录完整参数。"""
    def decorate(function):
        """缓存函数签名，保持原签名文档，运行期间仅提取安全关联键。"""
        signature=inspect.signature(function)
        def trace(args,kwargs):
            """明确指定追踪参数时读取其协议标识，其他参数和原文一律忽略。"""
            if not trace_argument:
                return None
            subject=signature.bind_partial(*args,**kwargs).arguments.get(trace_argument)
            return getattr(subject,"trace_id",None) or getattr(subject,"requestId",None)
        if inspect.iscoroutinefunction(function):
            @functools.wraps(function)
            async def asynchronous(*args,**kwargs):
                """异步阶段维持原调度、返回和异常传播；观测不增加网络请求。"""
                with recorder.span(stage,trace(args,kwargs)):
                    return await function(*args,**kwargs)
            return asynchronous
        @functools.wraps(function)
        def synchronous(*args,**kwargs):
            """同步阶段同样继承ContextVar，线程结束前保持真实跨度占用。"""
            with recorder.span(stage,trace(args,kwargs)):
                return function(*args,**kwargs)
        return synchronous
    return decorate

def _usage(value):
    """仅从已返回模型结果提取数值usage；供应商未提供时保持未知。"""
    try:
        if isinstance(value,dict):
            return value.get("usage")
        usage=getattr(value,"usage_metadata",None)
        if isinstance(usage,dict):
            return {target:usage[source] for source,target in (
                ("input_tokens","prompt_tokens"),("output_tokens","completion_tokens"),("total_tokens","total_tokens"))
                if source in usage}
        metadata=getattr(value,"response_metadata",None)
        return metadata.get("token_usage") if isinstance(metadata,dict) else None
    except Exception:
        # SDK统计扩展不属于业务结果；提取故障不能把已成功模型响应变成失败或额外重试。
        return None

async def traced_ainvoke(stage,operation,*args,**kwargs):
    """围绕一次实际异步模型调用计数，失败原样上抛且绝不额外重试。"""
    with recorder.span(stage) as span:
        span.model_usage(None)
        result=await operation(*args,**kwargs)
        # model_usage同时计数；先提取到临时容器，只复制usage，避免同一次调用重复累计。
        usage=Span(stage);usage.model_usage(_usage(result));span.usage=usage.usage
        return result

def traced_invoke(stage,operation,*args,**kwargs):
    """围绕一次实际同步模型调用计数，输入与结果只交给原业务调用方。"""
    with recorder.span(stage) as span:
        span.model_usage(None)
        result=operation(*args,**kwargs)
        usage=Span(stage);usage.model_usage(_usage(result));span.usage=usage.usage
        return result

def trace_copy(value):
    """测量一次原有深拷贝，仅记录次数；不额外序列化或保存私有检查点。"""
    with recorder.span("snapshot.copy") as span:
        span.count("copies")
        return copy.deepcopy(value)
