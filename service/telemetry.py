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
# SDK响应在领域适配器内转换时，把计数交给当前逻辑跨度，不新增一次模型调用。
_MODEL_SPAN=ContextVar("ag07_model_span",default=None)
# 只保存已校验入口的随机身份摘要，子跨度继承；不修改应用共享runtime字典。
_LINKS=ContextVar("ag07_operation_links",default=None)


@contextmanager
def operations_scope(runtime):
    """临时绑定当前应用的安全观测接收器，退出恢复原作用域；不创建线程或文件。"""
    token=_OPERATIONS.set(runtime)
    try:
        yield
    finally:
        _OPERATIONS.reset(token)


def _emit_operations(runtime, record, event_type='stage'):
    """把原AG06安全记录适配到AG07，不改原记录、计数分母或异常传播。"""
    if runtime is None:
        return
    try:
        from operations.events import make_event
        fields=dict(runtime['fields'])
        fields.update(_LINKS.get() or {})
        fields.update(stage=record['stage'],spanId=record['span_id'],parentSpanId=record['parent_id'],
                      traceKey=record['trace_key'],durationMs=record['duration_ms'],
                      status=record['status'],usage=record['usage'])
        if record['stage'].startswith('model.'):
            fields['modelId']=record['stage'].removeprefix('model.')
        runtime['sink'].offer(make_event(event_type,fields))
    except Exception:
        # 观测元信息失效不能吞原异常；非法事件交由sink计丢弃，不记录异常正文。
        try:runtime['sink'].offer({'eventType':'invalid'})
        except Exception:pass


@contextmanager
def _subject_links(subject):
    """只从固定请求属性获取内部身份，缺失run不由临时输入ID伪造。"""
    from operations.events import identity_key
    fields=dict(_LINKS.get() or {})
    for source,target in (('requestId','requestKey'),('run_id','runKey')):
        try:
            value=getattr(subject,source,None)
            if value is not None:fields[target]=identity_key(value)
        except Exception:
            # 统计属性异常只保留缺口，不吞掉业务函数原本的返回或异常。
            pass
    token=_LINKS.set(fields)
    try:yield
    finally:_LINKS.reset(token)


def _emit_request(runtime,span,status,duration=None):
    """根入口接收与终态使用同一span关联；不把input解释完成当成业务购买完成。"""
    # 普通Recorder阶段测量不是请求入口；只有observed绑定了请求作用域才产生请求生命周期。
    if span.stage not in {'input.total','run.total'} or _LINKS.get() is None:return
    _emit_operations(runtime,{'stage':span.stage,'span_id':span.span_id,'parent_id':span.parent_id,
        'trace_key':span.trace_key,'duration_ms':duration,'status':status,'usage':None},'request')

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
        names=("prompt_tokens","completion_tokens","total_tokens","cached_tokens")
        # 任何已出现的计数非法就整体未知，不能删除坏字段后误称usage可完整计价。
        if any(type(value[key]) is not int or value[key]<0 for key in names if key in value):
            self.usage=None
            return
        accepted={key:value[key] for key in names if key in value}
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
        _emit_request(runtime,span,'accepted')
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
                    _emit_request(runtime,span,status,record['duration_ms'])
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
        def subject(args,kwargs):
            """只返回约定的请求参数，不遍历正文、context或其他调用参数。"""
            return signature.bind_partial(*args,**kwargs).arguments.get(trace_argument) if trace_argument else None
        def trace(args,kwargs):
            """明确指定追踪参数时读取其协议标识，其他参数和原文一律忽略。"""
            if not trace_argument:
                return None
            value=subject(args,kwargs)
            return getattr(value,"trace_id",None) or getattr(value,"requestId",None)
        if inspect.iscoroutinefunction(function):
            @functools.wraps(function)
            async def asynchronous(*args,**kwargs):
                """异步阶段维持原调度、返回和异常传播；观测不增加网络请求。"""
                with _subject_links(subject(args,kwargs)):
                    with recorder.span(stage,trace(args,kwargs)):
                        return await function(*args,**kwargs)
            return asynchronous
        @functools.wraps(function)
        def synchronous(*args,**kwargs):
            """同步阶段同样继承ContextVar，线程结束前保持真实跨度占用。"""
            with _subject_links(subject(args,kwargs)):
                with recorder.span(stage,trace(args,kwargs)):
                    return function(*args,**kwargs)
        return synchronous
    return decorate

def _usage(value):
    """仅从已返回模型结果提取数值usage；供应商未提供时保持未知。"""
    try:
        if isinstance(value,dict):
            usage=value.get("usage")
        else:
            usage=getattr(value,"usage_metadata",None)
            if usage is None:usage=getattr(value,"usage",None)
            if usage is None:
                metadata=getattr(value,"response_metadata",None)
                usage=metadata.get("token_usage") if isinstance(metadata,dict) else None
        if usage is None:return None
        # TypeSafe使用usage对象input/output属性；LangChain与HTTP响应使用字典。
        # 仅取固定字段，不调用整个对象序列化，防止把响应正文带入普通事件。
        get=usage.get if isinstance(usage,dict) else lambda name,default=None:getattr(usage,name,default)
        result={}
        for target,aliases in (
            ('prompt_tokens',('prompt_tokens','input_tokens')),
            ('completion_tokens',('completion_tokens','output_tokens')),
            ('total_tokens',('total_tokens',)),('cached_tokens',('cached_tokens',))):
            for alias in aliases:
                count=get(alias)
                if count is not None:
                    result[target]=count
                    break
        # 两种公开缓存协议均表示输入子集；不存在就保留缺口，不推定零缓存。
        if 'cached_tokens' not in result:
            for parent,key in (('prompt_tokens_details','cached_tokens'),('input_token_details','cache_read')):
                details=get(parent)
                if isinstance(details,dict) and details.get(key) is not None:
                    result['cached_tokens']=details[key]
                    break
        return result or None
    except Exception:
        # SDK统计扩展不属于业务结果；提取故障不能把已成功模型响应变成失败或额外重试。
        return None


def capture_model_usage(response):
    """在领域转换前把响应usage交给当前逻辑跨度；作用域外无效，不改变业务结果。"""
    span=_MODEL_SPAN.get()
    if span is None:return
    # 临时容器只用于校验；不向原跨度再加model_calls，未知响应也不覆盖已采集事实。
    value=_usage(response)
    if value is not None:
        captured=Span(span.stage);captured.model_usage(value);span.usage=captured.usage


def model_request_hook(_request):
    """自有HTTP客户端发送前记录可观察尝试；不读取URL/凭据/正文，不保证服务端收到。

只在已绑定的逻辑模型跨度内工作。SDK内部不可见传输仍是unknown，回调本身不发送或重试。
"""
    runtime=_OPERATIONS.get();span=_MODEL_SPAN.get()
    if runtime is None or span is None:return
    try:
        from operations.events import make_event
        fields=dict(runtime['fields'])
        fields.update(_LINKS.get() or {})
        fields.update(status='attempted',stage=span.stage,modelId=span.stage.removeprefix('model.'),
                      spanId=uuid.uuid4().hex,parentSpanId=span.span_id,traceKey=span.trace_key)
        runtime['sink'].offer(make_event('model',fields))
    except Exception:
        # 接收器故障不能阻断原模型发送，非法观测交由已有丢弃通道计数。
        try:runtime['sink'].offer({'eventType':'invalid'})
        except Exception:pass


async def async_model_request_hook(request):
    """HTTPX异步回调适配，仅执行同一安全记录逻辑，无await网络或文件写入。"""
    model_request_hook(request)


def emit_tool_observation(status, name, request, task_id, action_version, error_code=None):
    """记录已验证工具边界的安全关联；调用者不能据HTTP成功冒称权威提交完成。

只摘要内部run/task/原幂等键，禁止保存用户、grant和payload；观测失败不影响原业务。
"""
    runtime=_OPERATIONS.get()
    if runtime is None:return
    try:
        from operations.events import make_event, identity_key, ERRORS
        fields=dict(runtime['fields'])
        fields.update(_LINKS.get() or {})
        fields.update(status=status,toolName=name,traceKey=identity_key(request.trace_id),
                      runKey=identity_key(request.run_id),taskKey=identity_key(task_id),
                      executionKeyHash=identity_key(f'{request.run_id}:{task_id}:{action_version}'),
                      errorCode=error_code if error_code in ERRORS else None,
                      spanId=uuid.uuid4().hex,parentSpanId=_PARENT.get())
        runtime['sink'].offer(make_event('tool',fields))
    except Exception:
        try:runtime['sink'].offer({'eventType':'invalid'})
        except Exception:pass

async def traced_ainvoke(stage,operation,*args,**kwargs):
    """围绕一次实际异步模型调用计数，失败原样上抛且绝不额外重试。"""
    with recorder.span(stage) as span:
        span.model_usage(None)
        token=_MODEL_SPAN.set(span)
        try:
            result=await operation(*args,**kwargs)
            capture_model_usage(result)
            return result
        finally:
            _MODEL_SPAN.reset(token)

def traced_invoke(stage,operation,*args,**kwargs):
    """围绕一次实际同步模型调用计数，输入与结果只交给原业务调用方。"""
    with recorder.span(stage) as span:
        span.model_usage(None)
        token=_MODEL_SPAN.set(span)
        try:
            result=operation(*args,**kwargs)
            capture_model_usage(result)
            return result
        finally:
            _MODEL_SPAN.reset(token)

def trace_copy(value):
    """测量一次原有深拷贝，仅记录次数；不额外序列化或保存私有检查点。"""
    with recorder.span("snapshot.copy") as span:
        span.count("copies")
        return copy.deepcopy(value)


def emit_admission_rejection(status_code):
    """记录实际入口拒绝供A04计数；不记录账号、正文或未经受理的业务身份。"""
    runtime=_OPERATIONS.get()
    if runtime is None:return
    try:
        from operations.events import make_event
        fields=dict(runtime['fields'])
        fields.update(status='denied',errorCode='RATE_LIMITED' if status_code==429 else 'DEPENDENCY_UNAVAILABLE')
        runtime['sink'].offer(make_event('admission',fields))
    except Exception:
        # 观测失效不能把拒绝变成放行，也不能用文件异常覆盖原HTTP状态。
        try:runtime['sink'].offer({'eventType':'invalid'})
        except Exception:pass
