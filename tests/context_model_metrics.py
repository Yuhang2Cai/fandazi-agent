"""CC10实验专用模型传输计量：装饰真实HTTP客户端，逐次保存响应usage及运行身份。

只在显式实验装配中安装，不修改生产路由、提示词、重试或业务工具。支持实际Qwen
使用的httpx及TypeSafe使用的httpx2；只记录白名单主机的POST，不保存正文、头或异常消息。
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import time


# asyncio.to_thread会复制当前上下文，分类SDK和异步解释器因而关联同一真实run/trace。
_scope = ContextVar('cc10_model_measurement_scope', default={})


class ModelMetrics:
    """实验进程内计量器；输出为忽略目录JSONL，各真实传输尝试写一行，缺失usage保持None。"""
    def __init__(self, output, allowed_hosts):
        """指定唯一输出和精确主机集合；锁只保护证据追加，不串行化实际模型请求。"""
        self.output = Path(output)
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self.allowed_hosts = frozenset(allowed_hosts)
        if not self.allowed_hosts: raise ValueError('实验模型主机白名单不能为空')
        self.lock = threading.Lock()

    @contextmanager
    def scope(self, *, user, session, run, trace):
        """使用可信RunRequest身份登记单轮；退出/异常均恢复上下文，不跨会话串联指标。"""
        token = _scope.set(dict(user=user, session=session, run=run, trace=trace))
        try: yield
        finally: _scope.reset(token)

    def accepts(self, request):
        """精确主机匹配避免业务端点混入；GET模型目录也不算生成调用。"""
        return request.method == 'POST' and request.url.host in self.allowed_hosts

    def record(self, request, response, started, error=None):
        """只投影usage、状态及异常类型；错误文本、提示词、认证头绝不写入证据。"""
        try: wire = json.loads(request.content)
        except (ValueError, TypeError): wire = {}
        # 标识来自受控模型配置；超长/非字符串标识不回写，防止异常请求内容进入结果。
        model = wire.get('model') if isinstance(wire, dict) else None
        if not isinstance(model, str) or len(model) > 100: model = None
        try: payload = response.json() if response is not None else {}
        except Exception:
            # 响应体截断或未读取时，元数据提取只能记未观测，不能覆盖原网络异常。
            payload = {}
        usage = payload.get('usage', {}) if isinstance(payload, dict) else {}
        if not isinstance(usage, dict): usage = {}
        incoming = usage.get('prompt_tokens', usage.get('input_tokens'))
        outgoing = usage.get('completion_tokens', usage.get('output_tokens'))
        # 供应商没有返回实际用量时保持未观测；布尔值也不能当成一个token。
        if type(incoming) is not int or incoming < 0: incoming = None
        if type(outgoing) is not int or outgoing < 0: outgoing = None
        # 同类ConnectError可能来自本机套接字资源、DNS或TLS；仅保留类型及数值系统码。
        # 禁止str(error)或repr(error)，它们可能含代理凭证、URL或请求正文；循环/过长链有界停止。
        chain=[];seen=set();cause=error
        while cause is not None and id(cause) not in seen and len(chain)<6:
            seen.add(id(cause))
            native={key:getattr(cause,key,None) for key in ('errno','winerror')}
            chain.append(dict(type=type(cause).__name__,**{
                key:value if type(value) is int else None for key,value in native.items()}))
            cause=cause.__cause__ or cause.__context__
        identity = _scope.get()
        row = dict(at=datetime.now(timezone.utc).isoformat(), model=model,
            status=response.status_code if response is not None else None,
            error=type(error).__name__ if error is not None else None,
            error_chain=chain,
            elapsed_ms=(time.perf_counter()-started)*1000,
            input_tokens=incoming, output_tokens=outgoing,
            background=not bool(identity), **{key:identity.get(key) for key in ('user','session','run','trace')})
        with self.lock:
            with self.output.open('a', encoding='utf-8') as target:
                target.write(json.dumps(row, ensure_ascii=False)+'\n')

    @contextmanager
    def install(self):
        """仅当前实验进程装饰send；SDK每次重试都会经过这里，退出时恢复原函数。

        当前实验模型均stream=False，读回响应体后客户端仍可正常解析同一缓存正文。
        流式模型响应没有JSON usage时保留未观测，绝不能以本地估算补成实际值。
        """
        import httpx
        import httpx2
        restored = []
        def sync_wrapper(original):
            """同步分类和重型兜底的每次HTTP发送分别计量，保留原异常及重试策略。"""
            def send(client, request, *args, **kwargs):
                if not self.accepts(request): return original(client, request, *args, **kwargs)
                started=time.perf_counter(); response=None; error=None
                try:
                    response=original(client, request, *args, **kwargs)
                    response.read()
                    return response
                except Exception as caught:
                    error=caught; raise
                finally: self.record(request, response, started, error)
            return send
        def async_wrapper(original):
            """异步解释/规划/回复沿同一传输边界计量，业务请求仍直接透传。"""
            async def send(client, request, *args, **kwargs):
                if not self.accepts(request): return await original(client, request, *args, **kwargs)
                started=time.perf_counter(); response=None; error=None
                try:
                    response=await original(client, request, *args, **kwargs)
                    await response.aread()
                    return response
                except Exception as caught:
                    error=caught; raise
                finally: self.record(request, response, started, error)
            return send
        try:
            for module in (httpx, httpx2):
                for cls, wrapper in ((module.Client, sync_wrapper), (module.AsyncClient, async_wrapper)):
                    original=cls.send; restored.append((cls, original)); cls.send=wrapper(original)
            yield self
        finally:
            for cls, original in reversed(restored): cls.send=original
