"""AG06真实断线测试入口：复用原生任务/工具/两库装配，仅增加鉴权资源计数观察。

该模块不进入生产入口，不生成业务成功或模型答案；计数不暴露请求、凭据及业务数据。
已知确认停点由既有真实Spring夹具准备，运行仍经过产品app/RunEngine/TaskRuntime。
"""
import asyncio
import os

from fastapi import Header

from service.auth import verify
from tests.task_fault_agent import create_fault_app


def create_profile_app():
    """构造本机专用应用；缺真实MySQL/后端配置即失败，不增加生产调试接口。"""
    app=create_fault_app()
    @app.get('/internal/v2/agent/ag06-stream-resources')
    async def resources(authorization:str|None=Header(default=None)):
        """持内部JWT只读本应用占用；当前观察请求不算待收束业务，实际生产者另精确计数。"""
        verify(authorization,os.environ['AGENT_INTERNAL_TOKEN'])
        coroutines=[task.get_coro().__qualname__ for task in asyncio.all_tasks() if not task.done()]
        return {'other_http_requests':max(0,app.state.work_lifecycle.stats['active']-1),
            'stream_producers':sum(name.endswith('runs.<locals>.produce') for name in coroutines),
            'queue_getters':sum(name=='Queue.get' for name in coroutines)}
    return app
