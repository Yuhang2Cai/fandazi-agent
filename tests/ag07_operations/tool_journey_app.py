"""02.4 零模型工具进程入口；只装配生产工具/回执客户端，不装配分类器或模型。

本文件仅由受信本地验收驱动启动；不是生产请求入口，也不替代08的模型/UI旅程。
一次真实提交的响应在传输返回后受控丢弃，用原执行键回查，绝不再次发送业务写。
"""
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import time

import httpx
from fastapi import FastAPI, Header, HTTPException

from operations.sink import configured_runtime
from service.auth import verify
from service.models import RunRequest, ToolFailure
from service.spring_client import SpringToolClient
from service.task_authority import TaskAuthorityClient
from service.telemetry import operations_scope
from tests.ag07_operations.tool_journey_guard import ToolJourneyGate


class LoseFirstResponse(httpx.AsyncBaseTransport):
    """只有第一次已完成的真实HTTP响应被丢弃；底层零重试、无响应替身。"""

    def __init__(self):
        """保存本实例传输与安全摘要，不保留授权头或完整结果。"""
        self.inner = httpx.AsyncHTTPTransport(retries=0)
        self.sends = 0
        self.first = None

    async def handle_async_request(self, request):
        """响应真实读完再触发ReadError；记录服务返回的真假，不预设提交成功。"""
        self.sends += 1
        response = await self.inner.handle_async_request(request)
        if self.sends == 1:
            raw = await response.aread()
            self.first = {'http_status': response.status_code, 'sha256': sha256(raw).hexdigest(),
                          'bytes': len(raw), 'received_at': time.time()}
            await response.aclose()
            raise httpx.ReadError('受控丢弃已收到的响应', request=request)
        return response

    async def aclose(self):
        """只关闭本实例拥有的传输池，不结束其他应用客户端。"""
        await self.inner.aclose()


def create_tool_app(secret, frozen_request, payload, tool_task_id):
    """由控制端绑定唯一合成请求；HTTP仅选择固定下一动作，不能修改身份/工具/载荷。"""
    request = RunRequest.model_validate(frozen_request)
    gate, transport = ToolJourneyGate(), LoseFirstResponse()
    client = SpringToolClient('http://127.0.0.1:18073',secret,transport=transport)
    authority = TaskAuthorityClient('http://127.0.0.1:18073',secret)
    runtime = configured_runtime()
    if runtime is None:
        raise ValueError('operations_required_for_journey')
    key = request.run_id+':'+tool_task_id+':1'
    state = {'gate':gate, 'transport':transport, 'close':None, 'runtime':runtime}

    @asynccontextmanager
    async def lifespan(app):
        """真正进程服务开始/结束时启停sink与池，结束结果供控制端核资源归还。"""
        runtime['sink'].start()
        try:
            yield
        finally:
            await client.aclose()
            await authority.aclose()
            state['close'] = runtime['sink'].close(5)

    app = FastAPI(lifespan=lifespan)
    app.state.journey = state

    @app.get('/health')
    async def health():
        """只报告本测试进程就绪，不宣称数据库或模型可用。"""
        return {'mode':'ag07-tool-zero-model'}

    @app.post('/journey/{operation}')
    async def act(operation:str,authorization:str|None=Header(default=None)):
        """私有控制JWT先核；额度在实际调用前消费，非预期错误封住后续动作。"""
        claims = verify(authorization,secret)
        if claims['sub'] != '910000':
            raise HTTPException(403,'非本轮控制主体')
        gate.reserve(operation)
        with operations_scope(runtime):
            try:
                if operation == 'receipt':
                    return {'operation':operation,'receipt':await authority.receipt(request,key)}
                selected = request
                if operation == 'denied':
                    # 真实外账号+原任务栅栏必须被Spring拒绝，不能改掉围栏绕开对象隔离。
                    selected = request.model_copy(update={'user_id':'910000'})
                try:
                    await client.invoke('create_group_buy_order',payload,selected,tool_task_id,1)
                except ToolFailure as failure:
                    if operation=='write_lost' and failure.uncertain and transport.first is not None:
                        return {'operation':operation,'outcome':'unknown','code':failure.code}
                    if operation=='denied' and failure.code=='FORBIDDEN' and not failure.uncertain:
                        return {'operation':operation,'outcome':'denied','code':failure.code}
                    raise
                raise ValueError('expected_guard_not_triggered')
            except Exception:
                gate.fail('unexpected')
                raise
    return app
