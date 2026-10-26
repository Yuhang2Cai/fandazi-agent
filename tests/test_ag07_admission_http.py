"""AG07入口次序与实际同步占用：使用真实ASGI协议和本地替身，不发送模型或数据库请求。"""
import asyncio
from types import SimpleNamespace
import time
import threading

import httpx
import jwt
import pytest

from service.admission import AdmissionController
from service.app import create_app
from tests.test_spring_tool_client import run_request


def test_rejection_precedes_claim_but_follows_owner_check(monkeypatch):
    """外人请求先403；本人容量拒绝503且不持久认领，释放后一次流完整回收。"""
    monkeypatch.setenv('AG07_ADMISSION_ENABLED', 'true')
    calls=[]
    class Engine:
        """只隔离业务执行；使用真实路由/JWT/准入/响应收束。"""
        async def preflight(self, request):
            """替身模拟只读归属，不模拟准入结果。"""
            calls.append('read')
            if request.session_id=='foreign':
                from fastapi import HTTPException
                raise HTTPException(403,'任务不属于当前会话')
        async def authorize(self, request):
            """代表不可提前发生的持久认领。"""
            calls.append('claim')
        async def execute(self, request, emit):
            """无领域动作的空流仍须归还许可。"""
            calls.append('execute')
    app=create_app(Engine(),'x'*40)
    assert hasattr(app.state,'admission'), '缺少HTTP准入装配'
    gate=app.state.admission
    async def scenario():
        """两个负例和一次成功顺序固定，无选择性重试。"""
        token=jwt.encode({'sub':'isolated-user','exp':int(time.time())+60},'x'*40,algorithm='HS256')
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test',trust_env=False) as client:
            lease=gate.acquire('occupier')
            raw=run_request().model_dump(by_alias=True)
            foreign=dict(raw,sessionId='foreign')
            denied=await client.post('/internal/v2/agent/runs',json=foreign,headers={'Authorization':'Bearer '+token})
            assert denied.status_code==403
            busy=await client.post('/internal/v2/agent/runs',json=raw,headers={'Authorization':'Bearer '+token})
            assert busy.status_code==503 and busy.headers['Retry-After']=='1'
            assert calls==['read','read']
            lease.close()
            good=await client.post('/internal/v2/agent/runs',json=raw,headers={'Authorization':'Bearer '+token})
            assert good.status_code==200 and calls==['read','read','read','claim','execute']
            assert gate.snapshot()['ordinary']==0
    asyncio.run(scenario())


def test_production_classifier_retains_thread_after_request_cancel(monkeypatch):
    """真实ProductionClassifier取消await后仍占准入，防止第二请求提前进入同一SDK。"""
    from sqlalchemy import create_engine
    from service.providers import ProductionClassifier
    gate=AdmissionController(enabled=True)
    value=ProductionClassifier(create_engine('sqlite://'))
    entered=threading.Event();finish=threading.Event()
    def inner(*args,**kwargs):
        """仅阻断外部模型依赖，保留生产同步入口及引用计数。"""
        entered.set();assert finish.wait(5)
    monkeypatch.setattr(value,'_decide_owned',inner)
    async def scenario():
        """任务finally归还拥有者，SDK屏障关闭后才归零。"""
        async def call():
            async with gate.acquire('u'):
                await asyncio.to_thread(value.decide_task,'合成','trace')
        request=asyncio.create_task(call())
        try:
            assert await asyncio.to_thread(entered.wait,2)
            request.cancel()
            with pytest.raises(asyncio.CancelledError):await request
            assert gate.snapshot()['ordinary']==1, '同步模型未结束就归还许可'
        finally:
            finish.set();await value.aclose()
        assert gate.snapshot()['ordinary']==0
    asyncio.run(scenario())


def test_run_engine_preflight_never_claims():
    """只读归属接口必须拆出持久认领，不能把原authorize直接当作准入前检查。"""
    from service.engine import RunEngine
    assert hasattr(RunEngine,'preflight'), '缺少认领前只读归属核查'
    calls=[]
    class Store:
        """没有save/claim，意外写入会直接失败。"""
        def load(self, run):
            """返回他人合法版本状态，检查必须拒绝。"""
            calls.append('load')
            return dict(userId='other',sessionId='isolated-session',intentSchemaVersion='2.0')
    fake=SimpleNamespace(store=Store(),task_runtime=None)
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        asyncio.run(RunEngine.preflight(fake,run_request()))
    assert error.value.status_code==403 and calls==['load']


def test_task_input_control_is_exact_and_cannot_smuggle_business(monkeypatch):
    """本人有效按钮的审核整句可用控制槽；夹带新业务文字仍需普通槽并被饱和拒绝。"""
    from service.task_inputs import TaskInputCoordinator
    from tests.test_task_input_ownership import directory
    monkeypatch.setenv('AG07_ADMISSION_ENABLED','true')
    calls=[]
    class Coordinator:
        """复用生产只读按钮校验，不模拟路由准入逻辑。"""
        def preflight(self,payload):
            return TaskInputCoordinator.preflight(self,payload)
        async def interpret(self,payload):
            calls.append(payload.query);return {'action':'pause'}
    app=create_app(SimpleNamespace(task_inputs=Coordinator()),'x'*40)
    raw=dict(schemaVersion='2.2',scope=dict(userId='u',sessionId='s',conversationEpoch='e'),
             requestId='r',query='暂停当前任务',directory=directory(),
             button=dict(taskId='task-0',taskVersion=3,action='pause'))
    async def scenario():
        token=jwt.encode({'sub':'u','exp':int(time.time())+60},'x'*40,algorithm='HS256')
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test',trust_env=False) as client:
            held=app.state.admission.acquire('occupier')
            try:
                blocked=await client.post('/internal/v2/agent/task-inputs/interpret',json=dict(raw,query='暂停后帮我买一个'),headers={'Authorization':'Bearer '+token})
                assert blocked.status_code==503, '业务输入未接入普通准入'
                allowed=await client.post('/internal/v2/agent/task-inputs/interpret',json=raw,headers={'Authorization':'Bearer '+token})
                assert allowed.status_code==200 and calls==['暂停当前任务']
                foreign=dict(raw,button=dict(taskId='foreign',taskVersion=3,action='pause'))
                denied=await client.post('/internal/v2/agent/task-inputs/interpret',json=foreign,headers={'Authorization':'Bearer '+token})
                assert denied.status_code==422 and calls==['暂停当前任务']
            finally:held.close()
            assert app.state.admission.snapshot()['control']==0
    asyncio.run(scenario())


def test_control_read_preserves_reserved_capacity(monkeypatch):
    """普通占满仍能回读原ACK；两控制槽用尽返回503，不进入有副作用的核查。"""
    monkeypatch.setenv('AG07_ADMISSION_ENABLED','true')
    calls=[]
    class Store:
        """只读身份核验允许访问原命令，不持久化新记录。"""
        def lookup(self,scope,command):
            calls.append('lookup');return dict(commandId=command,status='checkpoint_saved')
    app=create_app(SimpleNamespace(task_controls=Store()),'x'*40)
    async def scenario():
        token=jwt.encode({'sub':'u','exp':int(time.time())+60},'x'*40,algorithm='HS256')
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test',trust_env=False) as client:
            gate=app.state.admission;normal=gate.acquire('u')
            route='/internal/v2/agent/task-controls/original?sessionId=s&conversationEpoch=e'
            headers={'Authorization':'Bearer '+token}
            try:
                assert (await client.get(route,headers=headers)).status_code==200
                a=gate.acquire('u',control=True);b=gate.acquire('u',control=True)
                try:
                    denied=await client.get(route,headers=headers)
                    assert denied.status_code==503 and denied.headers['Retry-After']=='1'
                finally:a.close();b.close()
            finally:normal.close()
            assert gate.snapshot()['control']==0
    asyncio.run(scenario())


def test_rejection_emits_safe_event_without_changing_http_status():
    """A04必须看见真实准入拒绝，事件不含账号或请求内容，接收器失败不能放行。"""
    from service.admission import http_admission_scope,admit_http
    from service.telemetry import operations_scope
    from fastapi import HTTPException
    rows=[]
    sink=SimpleNamespace(offer=lambda event:rows.append(event))
    runtime={'sink':sink,'fields':dict(service='agent',releaseId='unknown')}
    gate=AdmissionController(enabled=True);held=gate.acquire('private-account')
    try:
        with operations_scope(runtime),http_admission_scope():
            with pytest.raises(HTTPException) as error:admit_http(gate,'private-other')
            assert error.value.status_code==503
    finally:held.close()
    assert len(rows)==1 and rows[0]['eventType']=='admission' and rows[0]['status']=='denied'
    assert 'private-' not in str(rows)
