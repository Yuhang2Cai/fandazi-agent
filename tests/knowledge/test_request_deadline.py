"""AG08同一请求截止测试：真实ASGI/协程取消，合成阶段仅用于可重复故障，不代替真实模型评测。"""
import asyncio
import importlib.util
import time
import jwt
import httpx
import pytest

SECRET='synthetic-deadline-test-key-012345678901234567890'
"""仅本地组件测试签名，不能用于任何部署或真实账号。"""


def module():
    """缺少整个截止能力时产生明确需求断言，不把导入错误算有效反例。"""
    assert importlib.util.find_spec('service.request_deadline'), '入口尚无贯穿各阶段的同一请求截止时间'
    from service import request_deadline
    return request_deadline


def test_remaining_is_shared_and_nested_scope_never_extends():
    """模拟排队与前阶段耗时；后阶段及嵌套调用只能消费剩余预算，不能重新领满额。"""
    api=module();clock=[10.0]
    with api.deadline_scope(seconds=3,clock=lambda:clock[0],wall=lambda:100.0) as first:
        clock[0]+=2
        assert first.remaining()==pytest.approx(1)
        with api.deadline_scope(seconds=8,clock=lambda:clock[0],wall=lambda:102.0) as nested:
            assert nested is first and api.current_deadline() is first
            assert nested.remaining()==pytest.approx(1)
        clock[0]+=1
        with pytest.raises(api.RequestDeadlineExceeded):first.remaining()
    assert api.current_deadline() is None


def test_signed_epoch_is_shortening_only_and_expired_is_rejected():
    """可信上游时间也只能缩短本机保护值；已过期请求不能开始业务，布尔/非法数值拒绝。"""
    api=module()
    with api.deadline_scope(seconds=3,epoch_ms=101000,clock=lambda:10.,wall=lambda:100.) as value:
        assert value.remaining()==1
    with api.deadline_scope(seconds=3,epoch_ms=999999999,clock=lambda:10.,wall=lambda:100.) as value:
        assert value.remaining()==3
    with pytest.raises(api.RequestDeadlineExceeded):
        with api.deadline_scope(seconds=3,epoch_ms=99000,wall=lambda:100.):pass
    for malformed in (True,'101000',-1,1.2):
        with pytest.raises(ValueError):
            with api.deadline_scope(seconds=3,epoch_ms=malformed):pass


def test_http_hook_reduces_each_stage_without_mutating_client_defaults():
    """同步SDK复制上下文后仍受剩余期限约束；原更短的连接池上限保留，过期不发送。"""
    api=module();clock=[1.]
    request=httpx.Request('POST','http://synthetic.invalid',extensions={'timeout':{'connect':1,'read':600,'pool':None,'write':20}})
    with api.deadline_scope(seconds=3,clock=lambda:clock[0]) as value:
        clock[0]+=1
        api.limit_http_timeout(request)
        assert request.extensions['timeout']=={'connect':1,'read':2,'pool':2,'write':2}
        clock[0]+=3
        with pytest.raises(api.RequestDeadlineExceeded):api.limit_http_timeout(request)


@pytest.mark.parametrize('streaming',[False,True])
def test_asgi_deadline_cancels_pipeline_and_never_reports_success(streaming):
    """多个阶段单独都很快但总量越界；取消执行finally，未开始第三段，不捏造成功或写入回滚。"""
    api=module()
    async def scenario():
        entered=[];messages=[];cleaned=False
        async def app(scope,receive,send):
            """精确构造顺序阶段，真实睡眠触发总截止；流模式先发送响应头验证半流收束。"""
            nonlocal cleaned
            try:
                if streaming:await send({'type':'http.response.start','status':200,'headers':[]})
                for name in ('queue','model','tool'):
                    entered.append(name);await asyncio.sleep(.065)
                await send({'type':'http.response.body','body':b'success','more_body':False})
            finally:cleaned=True
        middleware=api.RequestDeadlineMiddleware(app,secret=SECRET,seconds=.1)
        token=jwt.encode({'sub':'synthetic','exp':int(time.time())+30},SECRET,algorithm='HS256')
        async def receive():
            """中间件本身不消费业务正文；仅提供标准ASGI空请求。"""
            return {'type':'http.request','body':b'','more_body':False}
        async def send(message):
            """捕获真实发送顺序，不替换截止或取消实现。"""
            messages.append(message)
        scope={'type':'http','method':'POST','path':'/internal/v2/agent/runs','headers':[(b'authorization',('Bearer '+token).encode())]}
        before=set(asyncio.all_tasks());started=time.monotonic()
        await asyncio.wait_for(middleware(scope,receive,send),1)
        assert time.monotonic()-started<.5 and cleaned and entered==['queue','model']
        assert b'success' not in [row.get('body') for row in messages]
        assert messages[-1]['type']=='http.response.body' and not messages[-1].get('more_body',False)
        assert messages[0]['status']==(200 if streaming else 504)
        assert set(asyncio.all_tasks())==before
    asyncio.run(scenario())


def test_receiver_failure_propagates_and_cleans_owned_work():
    """底层接收器异常必须原样传播并取消归属工作，不能吞掉异常直到预算超时。"""
    api=module()
    async def scenario():
        entered=asyncio.Event();cleaned=asyncio.Event()
        async def app(scope,receive,send):
            """构造尚未完成的业务协程，检查接收错误路径同样执行finally。"""
            entered.set()
            try:await asyncio.sleep(1)
            finally:cleaned.set()
        async def receive():
            """指定网络接收故障，不使用配置错误或测试驱动错误替代反例。"""
            await entered.wait()
            raise ConnectionResetError('合成接收连接重置')
        async def send(message):raise AssertionError('接收失败后不得发送成功响应')
        token=jwt.encode({'sub':'synthetic','exp':int(time.time())+30},SECRET,algorithm='HS256')
        scope={'type':'http','method':'POST','path':'/internal/v2/agent/runs','headers':[(b'authorization',('Bearer '+token).encode())]}
        before=set(asyncio.all_tasks())
        with pytest.raises(ConnectionResetError,match='合成接收连接重置'):
            await api.RequestDeadlineMiddleware(app,secret=SECRET,seconds=2)(scope,receive,send)
        assert cleaned.is_set() and set(asyncio.all_tasks())==before
    asyncio.run(scenario())


def test_app_wires_deadline_into_real_stream_lifecycle(monkeypatch):
    """真实应用装配必须取消自身生产者并归还请求所有权，不仅单独模块测试通过。"""
    module()
    from service.app import create_app
    from tests.test_spring_tool_client import run_request
    monkeypatch.setenv('AG08_REQUEST_BUDGET_SECONDS','0.1')
    class Engine:
        """明确合成等待引擎；只测HTTP应用取消，不声称真实模型正确性。"""
        stopped=False
        async def authorize(self,request):
            """本例无持久身份，只验证生产HTTP生命周期装配；业务归属在专门测试中核对。"""
            return None
        async def execute(self,request,emit):
            """保留流开始但延迟终态，截止必须运行清理且不能继续发成功。"""
            try:
                await emit('run_started',{})
                await asyncio.sleep(2)
                await emit('run_completed',{'message':'不得出现'},'succeeded')
            finally:self.stopped=True
    async def scenario():
        engine=Engine();app=create_app(engine,SECRET)
        raw=run_request().model_dump(by_alias=True)
        token=jwt.encode({'sub':raw['userId'],'exp':int(time.time())+30},SECRET,algorithm='HS256')
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://synthetic') as client:
            response=await client.post('/internal/v2/agent/runs',json=raw,headers={'Authorization':'Bearer '+token})
        assert engine.stopped and 'run_completed' not in response.text
        assert app.state.work_lifecycle.stats['active']==0
    asyncio.run(scenario())


def test_concurrent_requests_have_separate_deadlines():
    """两个并发协程独立余额，不能因共享HTTP池把慢请求的期限传给另一个用户。"""
    api=module()
    async def scenario():
        async def one(seconds):
            """调度到另一个协程再返回，专门验证ContextVar而非顺序调用。"""
            with api.deadline_scope(seconds) as value:
                await asyncio.sleep(0)
                assert api.current_deadline() is value
                return value
        first,second=await asyncio.gather(one(1),one(5))
        assert first is not second and second.ends_at-first.ends_at>3.9
        assert api.current_deadline() is None
    asyncio.run(scenario())


def test_expired_signed_request_never_starts_work_and_public_header_is_ignored():
    """已签名过期期限拒绝业务，未签名普通头不能给请求续期；原业务异常也不能被改为401。"""
    api=module()
    async def scenario():
        calls=[];messages=[]
        async def app(scope,receive,send):
            """若到达则保留调用事实并抛领域错误，外层必须原样传播。"""
            calls.append(api.current_deadline().remaining());raise ValueError('合成业务错误')
        async def receive():return {'type':'http.request','body':b''}
        async def send(message):messages.append(message)
        middleware=api.RequestDeadlineMiddleware(app,secret=SECRET,seconds=1)
        claims={'sub':'synthetic','exp':int(time.time())+30,api.CLAIM:int(time.time()*1000)-1000}
        def scope_for(value):
            """普通HTTP头携带远期期限也不被信任；只有内部签名载荷参与换算。"""
            token=jwt.encode(value,SECRET,algorithm='HS256')
            return {'type':'http','method':'POST','path':'/internal/v2/agent/runs',
                'headers':[(b'authorization',('Bearer '+token).encode()),(b'x-request-deadline',b'99999999999999')]}
        await middleware(scope_for(claims),receive,send)
        assert not calls and messages[0]['status']==504
        claims.pop(api.CLAIM)
        with pytest.raises(ValueError,match='合成业务错误'):await middleware(scope_for(claims),receive,send)
        assert len(calls)==1 and 0<calls[0]<=1
    asyncio.run(scenario())


@pytest.mark.parametrize('path',['/internal/v2/agent/runs','/internal/v2/agent/task-inputs/interpret'])
def test_disconnect_before_response_cancels_owned_work_without_waiting_for_budget(path):
    """请求正文已读完但尚未发响应头时断连，必须立即取消当前工作，不能等总预算才回收。"""
    api=module()
    async def scenario():
        incoming=asyncio.Queue();await incoming.put({'type':'http.request','body':b'{}','more_body':False})
        entered=asyncio.Event();cleaned=asyncio.Event();sent=[]
        async def app(scope,receive,send):
            """合成可取消工作仅用于网络故障，不替代真实模型；读完正文后模拟慢归属解释。"""
            assert (await receive())['body']==b'{}'
            entered.set()
            try:
                await asyncio.sleep(.35)
                await send({'type':'http.response.start','status':200,'headers':[]})
                await send({'type':'http.response.body','body':b'incorrect-success'})
            finally:cleaned.set()
        async def send(message):sent.append(message)
        token=jwt.encode({'sub':'synthetic','exp':int(time.time())+30},SECRET,algorithm='HS256')
        scope={'type':'http','method':'POST','path':path,'headers':[(b'authorization',('Bearer '+token).encode())]}
        before=set(asyncio.all_tasks())
        task=asyncio.create_task(api.RequestDeadlineMiddleware(app,secret=SECRET,seconds=1)(scope,incoming.get,send))
        await asyncio.wait_for(entered.wait(),1)
        started=time.monotonic();await incoming.put({'type':'http.disconnect'})
        await asyncio.wait_for(task,1)
        assert time.monotonic()-started<.2,'响应头前断连没有传递取消，工作仍运行到正常完成'
        assert cleaned.is_set() and not sent,'断连后不能继续发成功或虚构回滚'
        assert set(asyncio.all_tasks())==before,'取消监听或业务子协程未回收'
    asyncio.run(scenario())
