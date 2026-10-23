"""AG06事件背压金标：有界缓冲、无哨兵结束、断线/关闭收束与迟到模型/未知写隔离。

队列与ASGI用真实实现和可控屏障，外部模型/业务在单元场景明确使用合成边界；
真实TCP断线、双库及原业务键另在本任务在线报告提供，不能由本文件冒称通过。
"""
import asyncio
import json
import threading
import time
import uuid
from types import SimpleNamespace

import jwt
import pytest

from service import streaming
from service.contracts import Contracts
from service.engine import RunEngine
from service.streaming import EventStream
from tests.test_agent_service_api import MemoryStore
from tests.test_spring_tool_client import run_request,tool_case


def channel(capacity=64):
    """先断言真实能力存在，使缺失行为产生指定断言而不是导入错误。"""
    assert hasattr(streaming,'EventChannel'),'尚无数据/完成分离的有界事件通道'
    return streaming.EventChannel(capacity=capacity)


@pytest.mark.parametrize('capacity',[1,64])
def test_slow_consumer_preserves_every_sequence_and_terminal(capacity):
    """先精确填满通道再放行消费者；完成信号不能挤掉任何数据或最后终态。"""
    async def scenario():
        value=channel(capacity);stream=EventStream(run_request(),Contracts(),value)
        async def produce():
            """生产总数超过容量，finally只标完成，不等待消费者腾出哨兵位置。"""
            try:
                for index in range(capacity+2):await stream.emit('text_delta',{'delta':str(index)})
                await stream.emit('run_completed',{'message':'合成完成'},'succeeded')
            finally:value.finish()
        producer=asyncio.create_task(produce());await asyncio.sleep(0)
        assert value.qsize()==capacity and not producer.done()
        rows=[]
        async for raw in value.events():
            rows.append(json.loads(raw));await asyncio.sleep(0)
        await producer
        assert [row['sequence'] for row in rows]==list(range(capacity+3))
        assert rows[-1]['eventType']=='run_completed' and rows[-1]['status']=='succeeded'
        assert value.stats['peak']==capacity and value.stats['queued']==0
    asyncio.run(scenario())


def test_finish_and_abort_never_wait_for_space_in_full_queue():
    """容量1满时取消生产者仍在1秒内结束；不能在finally放None导致永久等待。"""
    async def scenario():
        value=channel(1);entered=asyncio.Event()
        async def produce():
            """第二个put必然等待，没有真实消费者可以腾空间。"""
            try:
                await value.put(b'first');entered.set();await value.put(b'second')
            finally:value.finish()
        producer=asyncio.create_task(produce());await entered.wait();await asyncio.sleep(0)
        assert value.qsize()==1 and not producer.done()
        value.abort();producer.cancel()
        with pytest.raises(asyncio.CancelledError):await asyncio.wait_for(producer,1)
        assert value.finished.is_set() and value.qsize()==0
        assert [row async for row in value.events()]==[]
        with pytest.raises(asyncio.CancelledError):await value.put(b'late')
    asyncio.run(scenario())


def test_cancel_empty_receiver_leaves_no_waiter_tasks():
    """空队列同时等数据/完成时被取消，两个内部等候任务都必须回收。"""
    async def scenario():
        value=channel();before=set(asyncio.all_tasks())
        pending=asyncio.create_task(anext(value.events()));await asyncio.sleep(0)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):await asyncio.wait_for(pending,1)
        assert not (set(asyncio.all_tasks())-before),'接收取消后遗留队列/完成等待者'
        value.finish()
    asyncio.run(scenario())


def test_exception_terminal_is_delivered_before_completed_and_empty():
    """异常结束仍交付真实error终态，完成事件只是内部信号，不能冒充公开run_completed。"""
    async def scenario():
        value=channel(1);stream=EventStream(run_request(),Contracts(),value)
        async def produce():
            """模拟应用捕获异常后依原协议发error，满队列需要消费者正常施加背压。"""
            try:
                await stream.emit('text_delta',{'delta':'开始'})
                await stream.emit('error',{'code':'INTERNAL_ERROR','message':'合成失败','retryable':False},'failed')
            finally:value.finish()
        producer=asyncio.create_task(produce())
        rows=[json.loads(raw) async for raw in value.events()];await producer
        assert [row['sequence'] for row in rows]==[0,1] and rows[-1]['eventType']=='error'
        assert rows[-1]['status']=='failed' and value.stats['peak']==1
    asyncio.run(scenario())


def test_request_lifecycle_cancels_only_owned_requests_and_rejects_new_work():
    """关闭只取消已经登记的请求；外部任务不受影响，重复关闭和新受理都不能漏过。"""
    assert hasattr(streaming,'WorkLifecycle'),'尚无应用请求所有权与关闭前停止受理'
    async def scenario():
        lifecycle=streaming.WorkLifecycle();entered=asyncio.Event();ended=asyncio.Event()
        async def own():
            """登记本应用请求，取消时必须真实执行finally。"""
            async with lifecycle.request():
                entered.set()
                try:await asyncio.Event().wait()
                finally:ended.set()
        external=asyncio.create_task(asyncio.Event().wait());request=asyncio.create_task(own())
        try:
            await entered.wait();await asyncio.wait_for(lifecycle.aclose(),1);await lifecycle.aclose()
            assert ended.is_set() and request.cancelled() and not external.done()
            assert lifecycle.stats['active']==0 and not lifecycle.accepting
            with pytest.raises(RuntimeError,match='关闭'):
                async with lifecycle.request():pass
        finally:
            external.cancel();await asyncio.gather(external,request,return_exceptions=True)
    asyncio.run(scenario())


def asgi_input(secret):
    """构造与既有2.0公开契约相同的内部请求，JWT只属于本例合成用户。"""
    request=run_request();body=request.model_dump(by_alias=True,exclude_none=True)
    token=jwt.encode({'sub':request.user_id,'exp':int(time.time())+60},secret,algorithm='HS256')
    scope={'type':'http','asgi':{'version':'3.0','spec_version':'2.0'},'http_version':'1.1',
        'method':'POST','scheme':'http','path':'/internal/v2/agent/runs','raw_path':b'/internal/v2/agent/runs',
        'root_path':'','query_string':b'','server':('isolated',80),'client':('127.0.0.1',40001),
        'headers':[(b'content-type',b'application/json'),(b'authorization',('Bearer '+token).encode())]}
    return scope,json.dumps(body).encode()


@pytest.mark.parametrize('mode',['disconnect','send_error'])
def test_app_default_buffer_is_64_and_full_disconnect_finishes(monkeypatch,mode):
    """实际ASGI2.0断线/2.4发送失败都必须先结束生产者，再结束HTTP处理，不依赖GC。"""
    from service import app as module
    captured=[];original=module.EventStream
    def capture(request,contracts,queue):
        """仅观察生产应用实际传给EventStream的缓冲，不替换它的put/get语义。"""
        captured.append(queue);return original(request,contracts,queue)
    monkeypatch.setattr(module,'EventStream',capture)
    async def scenario():
        body_started=asyncio.Event();disconnect=asyncio.Event();send_release=asyncio.Event();finished=asyncio.Event()
        class Engine:
            """只生成合法公开文本，网络/模型不在本例假充真实业务。"""
            async def authorize(self,request):pass
            async def execute(self,request,emit):
                try:
                    for index in range(200):await emit('text_delta',{'delta':str(index)})
                    await emit('run_completed',{'message':'合成完成'},'succeeded')
                finally:finished.set()
        secret='synthetic-stream-secret-'*3;app=module.create_app(engine=Engine(),internal_secret=secret)
        scope,body=asgi_input(secret);sent=False
        if mode=='send_error':scope['asgi']['spec_version']='2.4'
        async def receive():
            """正文只交一次，后续只有真实断线信号，不循环发送空请求。"""
            nonlocal sent
            if not sent:sent=True;return {'type':'http.request','body':body,'more_body':False}
            await disconnect.wait();return {'type':'http.disconnect'}
        async def send(event):
            """第一段body写出被阻塞，模拟内核/客户端慢读取。"""
            if event['type']=='http.response.body' and event.get('body'):
                body_started.set();await send_release.wait()
                if mode=='send_error':raise OSError('合成客户端连接已关闭')
        request=asyncio.create_task(app(scope,receive,send))
        try:
            await asyncio.wait_for(body_started.wait(),1);await asyncio.sleep(0)
            assert len(captured)==1 and captured[0].maxsize==64,'应用仍使用无界事件队列'
            assert captured[0].qsize()<=64
            if mode=='disconnect':disconnect.set();await asyncio.wait_for(request,1)
            else:
                from starlette.requests import ClientDisconnect
                send_release.set()
                with pytest.raises(ClientDisconnect):await asyncio.wait_for(request,1)
            assert finished.is_set(),'满队列断线没有停止本请求生产者'
        finally:
            disconnect.set();send_release.set()
            if not request.done():request.cancel()
            await asyncio.gather(request,return_exceptions=True)
    asyncio.run(scenario())


def test_cancelled_sync_classifier_keeps_real_occupancy_and_cannot_apply_late_result():
    """取消to_thread的等待不等于线程结束，迟到的意图不能创建业务状态或发工具。"""
    from service.providers import ProductionClassifier
    started=threading.Event();release=threading.Event();tools=[]
    class Classifier(ProductionClassifier):
        """仅在真实同步占用内部设置屏障，复用ProductionClassifier的计数/关闭机制。"""
        def _decide_owned(self,*args,**kwargs):
            started.set();assert release.wait(3);return SimpleNamespace(intent='greeting')
    async def scenario():
        classifier=Classifier(None);store=MemoryStore();engine=RunEngine(classifier,None,tools,store)
        async def emit(*args,**kwargs):pass
        pending=asyncio.create_task(engine.execute(run_request(),emit))
        try:
            assert await asyncio.to_thread(started.wait,1)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):await asyncio.wait_for(pending,1)
            assert classifier._active_classifications==1 and not classifier._classification_idle.is_set()
            assert store.rows=={} and tools==[]
            close=asyncio.create_task(classifier.aclose());await asyncio.sleep(0);assert not close.done()
            release.set();await asyncio.wait_for(close,1)
            assert classifier._active_classifications==0 and store.rows=={} and tools==[]
        finally:
            release.set();await asyncio.gather(pending,return_exceptions=True);await classifier.aclose()
    asyncio.run(scenario())


def test_app_shutdown_drains_http_before_closing_pools_and_rejects_late_request():
    """退出生命周期必须先让请求finally结束，再关池；关闭后HTTP不能启动第二个执行。"""
    from service.app import create_app
    async def scenario():
        entered=asyncio.Event();finished=asyncio.Event();closed=asyncio.Event();calls=[]
        class Owner:
            """池创建者的关闭是检查点，不能在仍有请求运行时提前回收。"""
            async def aclose(self):
                assert finished.is_set(),'应用关闭先关池、尚未收束HTTP生产者'
                closed.set()
        class Engine:
            """在真实HTTP生产协程中等待取消，finally回执证明已结束。"""
            resources=Owner()
            async def authorize(self,request):pass
            async def execute(self,request,emit):
                calls.append(1);entered.set()
                try:await asyncio.Event().wait()
                finally:finished.set()
        secret='synthetic-shutdown-'*3;app=create_app(engine=Engine(),internal_secret=secret)
        scope,body=asgi_input(secret);sent=False
        async def receive():
            """正常正文之后保持连接，退出应用自身必须收束它。"""
            nonlocal sent
            if not sent:sent=True;return {'type':'http.request','body':body,'more_body':False}
            await asyncio.Event().wait()
        async def send(event):pass
        pending=None
        try:
            async with app.router.lifespan_context(app):
                pending=asyncio.create_task(app(scope,receive,send));await asyncio.wait_for(entered.wait(),1)
            assert closed.is_set() and finished.is_set()
            await asyncio.gather(pending,return_exceptions=True)
            assert app.state.work_lifecycle.stats['active']==0
            statuses=[]
            async def response(event):
                """关闭后的响应必须是503，不能再建立Stream或模型请求。"""
                if event['type']=='http.response.start':statuses.append(event['status'])
            await asyncio.wait_for(app(scope,receive,response),1)
            assert statuses==[503] and calls==[1]
        finally:
            if pending is not None and not pending.done():pending.cancel()
            if pending is not None:await asyncio.gather(pending,return_exceptions=True)
    asyncio.run(scenario())


def test_stream_capacity_is_trusted_and_cannot_exceed_64(tmp_path):
    """默认64只来自可信部署配置，0/65/布尔/字符串都不能扩大或取消有界性。"""
    from service.runtime_resources import load_resource_settings
    settings=load_resource_settings()
    assert settings.get('streaming')=={'queue_capacity':64},'部署尚未固定事件容量64'
    for invalid in [0,65,True,'64']:
        settings['streaming']['queue_capacity']=invalid
        path=tmp_path/'invalid.json';path.write_text(json.dumps(settings),encoding='utf-8')
        with pytest.raises(ValueError):load_resource_settings(path)


@pytest.mark.parametrize('point',['before','sent','completed'])
def test_disconnect_write_points_preserve_unknown_or_committed_checkpoint(point):
    """发送前/已发送断线保留原写标记；已保存终态后断线保留成功，不产生第二次写。"""
    async def scenario():
        entered=asyncio.Event();blocked=asyncio.Event();calls=[];store=MemoryStore()
        payload,result=tool_case('request_refund')
        class Tools:
            """固定合法写结果；sent屏障模拟请求已发而响应尚未交付。"""
            async def invoke(self,name,arguments,request,task_id,version):
                calls.append((name,task_id,version))
                if point=='sent':entered.set();await blocked.wait()
                return result
        engine=RunEngine(None,None,Tools(),store);request=run_request()
        state={'runId':request.run_id,'userId':request.user_id,'sessionId':request.session_id,
            'intent':'refund_after_sale','phase':'confirmation','status':'running','slots':{}}
        async def emit(kind,body,*args,**kwargs):
            """只阻塞指定边界；completed发生在_finish已真实保存终态之后。"""
            if (point=='before' and kind=='progress' and body['stepStatus']=='running') or (point=='completed' and kind=='run_completed'):
                entered.set();await blocked.wait()
        async def work():
            """原_call及原_finish是被测实现，未在测试中手造未知或成功快照。"""
            await engine._call(state,request,emit,'request_refund',payload,'提交退款',task_id='original-write')
            await engine._finish(state,emit,'退款已申请')
        pending=asyncio.create_task(work())
        try:
            await asyncio.wait_for(entered.wait(),1);pending.cancel()
            with pytest.raises(asyncio.CancelledError):await asyncio.wait_for(pending,1)
            saved=store.load(request.run_id)
            if point=='completed':assert saved['status']=='succeeded' and not saved.get('inFlightWrite')
            else:assert saved['inFlightWrite']=='original-write'
            assert len(calls)==(0 if point=='before' else 1),'断线导致隐式重发业务'
        finally:blocked.set();await asyncio.gather(pending,return_exceptions=True)
    asyncio.run(scenario())


def test_ten_rounds_real_local_network_resources_stay_bounded(tmp_path):
    """完整固定长运行只用本机替身：650次真实TCP、10次超载及取消，不冒称650次在线模型。"""
    import os
    from tests.ag06_performance.resource_stress import run_stress
    output=os.getenv('AG06_STRESS_OUTPUT') or tmp_path/'resource-stress.json'
    result=run_stress(output)
    assert result['status']=='passed' and len(result['rounds'])==10
    assert result['final']['model_requests']==650 and result['final']['read_requests']==160
    assert sum(row['expected_queue_full'] for row in result['rounds'])==10
    assert result['driver_cleanup']=={'forced_socket_closures':0,'owned_threads_alive':0}


def test_stress_identity_freezes_relevant_inputs_and_detects_drift(tmp_path):
    """长运行须先固定相关字节，产品变化使证据失效；普通旁支笔记不影响本轮机械输入。"""
    import shutil
    from pathlib import Path
    from tests.ag06_performance import resource_stress
    assert hasattr(resource_stress,'source_identity'),'长运行缺少运行前的相关源码/配置/标准身份'
    original=resource_stress.source_identity()
    assert original['files']['docs/superpowers/specs/2026-10-23-ag06-latency-resource-design.md']=='797ea5ce5a022cf93731f9d6db856add9f040831d0fc3eb7733252a06f7813b0'
    root=Path(__file__).resolve().parents[1]
    for relative in original['files']:
        target=tmp_path/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/relative,target)
    before=resource_stress.source_identity(tmp_path)
    assert before['files']==original['files'] and all(not name.endswith('.env') for name in before['files'])
    (tmp_path/'unrelated-notes.txt').write_text('无关进度笔记',encoding='utf-8')
    assert resource_stress.source_identity(tmp_path)==before
    target=tmp_path/'service/streaming.py';target.write_bytes(target.read_bytes()+b'\n')
    assert resource_stress.source_identity(tmp_path)!=before,'相关源码漂移仍复用旧长运行证据'


def test_stress_server_close_releases_its_idle_keepalive_workers():
    """驱动自身也须关闭已接受的保活socket/线程，不能把测试服务残留当产品资源变化。"""
    import httpx
    from tests.ag06_performance.resource_stress import LocalResourceServer
    server=LocalResourceServer().start();client=httpx.Client(trust_env=False,timeout=2)
    try:
        assert client.post(server.url+'/v1/chat/completions',json={'index':0}).json()=={'ok':True,'index':0}
        assert server.connections==1
        server.close()
        assert server.connections==0,'驱动close只关监听，没有关闭自己的保活连接/处理线程'
    finally:client.close();server.close()
