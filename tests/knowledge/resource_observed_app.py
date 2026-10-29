"""AG08 取消验收的只读观察入口：完整生产工厂、真实依赖，不替换模型或业务执行。

仅本任务私有实例加载。额外端点须内部 JWT，只输出计数，不读取业务正文、密钥或模型回答；
该装配用于取消定位，不能冒充没有观察开销的正式性能样本。
"""
import asyncio
import os

from fastapi import Header
from service.app import create_app
from service.auth import verify


def create_observed_app():
    """原生产生命周期保持不变，仅挂载鉴权后的资源计数读取。"""
    app = create_app()

    @app.get('/internal/v2/agent/ag08-resources')
    async def resources(authorization: str | None = Header(default=None)):
        """核对内部签名后读取当前占用；观察请求自身不算未回收的业务请求。"""
        verify(authorization, os.environ['AGENT_INTERNAL_TOKEN'])
        engine = app.state.engine
        names = [task.get_coro().__qualname__ for task in asyncio.all_tasks() if not task.done()]
        classifier = engine.classifier
        # 同步 SDK 取消协程后仍可能执行；读它真正的线程计数，不能只数 asyncio 任务。
        with classifier._classification_models_lock:
            classifications = classifier._active_classifications
        model = getattr(engine, 'task_model_transport', None)
        scheduler = engine.readonly_scheduler
        return dict(other_http_requests=max(0, app.state.work_lifecycle.stats['active'] - 1),
            stream_producers=sum(name.endswith('runs.<locals>.produce') for name in names),
            queue_getters=sum(name == 'Queue.get' for name in names),
            synchronous_classifications=classifications,
            task_model_active=model._active if model else 0,
            task_model_retired_idle=model.retired_idle_clients if model else 0,
            readonly=scheduler.stats if scheduler else None,
            admission=app.state.admission.snapshot())

    return app
