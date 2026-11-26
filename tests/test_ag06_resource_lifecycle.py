"""AG06资源边界金标：真实客户端序列化，验证所有权、身份、代际在途与同步取消；不替代在线验收。"""
import asyncio
import importlib
import importlib.util
import inspect
import json
import threading
from types import SimpleNamespace

import httpx
import jwt
import pytest

from service import providers
from service.spring_client import SpringToolClient
from service.task_authority import TaskAuthorityClient
from tests.test_spring_tool_client import run_request,tool_case


def resources():
    """模块缺失先产生明确能力断言，不能以导入异常充当有效失败。"""
    assert importlib.util.find_spec('service.runtime_resources') is not None,'缺少显式资源所有权与独立连接池'
    return importlib.import_module('service.runtime_resources')


def test_runtime_pools_are_separate_bounded_and_closed_once():
    """业务32/16与管理8/4必须独立，重复关闭不创建请求或额外资源。"""
    api=resources()
    async def scenario():
        value=api.RuntimeResources('http://127.0.0.1:1')
        assert value.business is not value.authority
        assert value.settings['business']=={'max_connections':32,'max_keepalive_connections':16,'timeout_seconds':20}
        assert value.settings['authority']=={'max_connections':8,'max_keepalive_connections':4,'timeout_seconds':5}
        assert value.business.headers.get('Authorization') is None
        await value.aclose();await value.aclose()
        assert value.business.is_closed and value.authority.is_closed
    asyncio.run(scenario())


@pytest.mark.parametrize('field,value',[('max_connections',True),('max_connections',0),('max_keepalive_connections',33),('timeout_seconds',19)])
def test_trusted_resource_configuration_rejects_invalid_limits(tmp_path,field,value):
    """非法正整数、空闲大于总量或悄悄缩短超时都必须在启动时拒绝，不按聊天修正。"""
    api=resources();data=api.load_resource_settings();data['business'][field]=value
    path=tmp_path/'resources.json';path.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(ValueError):api.load_resource_settings(path)


def test_borrowed_tool_client_keeps_each_identity_and_is_not_closed():
    """同池并发两个用户仍各签JWT/幂等键；调用包装器不得关闭创建者注入的池。"""
    assert 'client' in inspect.signature(SpringToolClient).parameters,'工具客户端尚不能注入生命周期连接池'
    sent=[];payload,data=tool_case('query_faq')
    async def receive(request):
        """保留真正HTTP请求序列化，响应仅含本例固定的合法FAQ。"""
        sent.append((jwt.decode(request.headers['Authorization'][7:],'synthetic-secret',algorithms=['HS256'])['sub'],json.loads(request.content)))
        await asyncio.sleep(0)
        # 合法 FAQ 夹具必须同时声明当前交付能力；缺头拒绝由 AG08 专项覆盖。
        return httpx.Response(200,json={'schemaVersion':'1.1','ok':True,'data':data,'error':None},headers={'X-Knowledge-Authority':'delivery-v1'})
    async def scenario():
        network=httpx.AsyncClient(base_url='https://spring.invalid',transport=httpx.MockTransport(receive),trust_env=False)
        wrapper=SpringToolClient('https://spring.invalid','synthetic-secret',client=network)
        try:
            left=run_request('left');right=run_request('right');left.user_id='left';right.user_id='right'
            result=await asyncio.gather(*(wrapper.invoke('query_faq',payload,r,'faq') for r in [left,right]))
            assert result==[data,data]
            await wrapper.aclose();assert not network.is_closed
        finally:await network.aclose()
    asyncio.run(scenario())
    assert {user for user,_ in sent}=={'left','right'}
    assert all(user==body['userId'] and body['idempotencyKey']=='isolated-run:faq:1' for user,body in sent)


def test_authority_borrowed_client_preserves_unknown_and_conflict_mapping():
    """目标提交断线仍是Unknown、明确409仍是Conflict；连接池不能引入重发。"""
    from service.goal_runtime import GoalRevisionUnknown
    from conversation.tasks import TaskConflict
    assert 'client' in inspect.signature(TaskAuthorityClient).parameters,'管理客户端尚不能复用独立池'
    calls=[]
    def receive(request):
        """用两次明确调用分别模拟断线和拒绝，不将第一次失败重试成第二次响应。"""
        calls.append(request)
        if len(calls)==1:raise httpx.ReadError('合成丢响应',request=request)
        return httpx.Response(409,json={})
    async def scenario():
        network=httpx.AsyncClient(base_url='https://authority.invalid',transport=httpx.MockTransport(receive),trust_env=False)
        value=TaskAuthorityClient('https://authority.invalid','synthetic-secret',client=network)
        try:
            with pytest.raises(GoalRevisionUnknown):await value._goal_revision_request('POST','','u',body={})
            assert len(calls)==1
            with pytest.raises(TaskConflict):await value._goal_revision_request('POST','','u',body={})
            await value.aclose();assert not network.is_closed
        finally:await network.aclose()
    asyncio.run(scenario());assert len(calls)==2


def test_task_generation_stays_open_until_last_inflight_then_closes(monkeypatch):
    """第33次换代时旧代还有请求，不能提前关闭；最后请求结束立即回收，不等应用退出。"""
    clients=[];sent=[];original=httpx.AsyncClient
    started=asyncio.Event();release=asyncio.Event()
    async def receive(request):
        """第一个旧代请求卡在网络屏障，其余明确调用推动32次边界。"""
        index=json.loads(request.content)['index'];sent.append(index)
        if index==0:started.set();await release.wait()
        return httpx.Response(200,json={'ok':True})
    def factory(**kwargs):
        """保留真实HTTP客户端与关闭状态，隔离远程模型而不替代代际实现。"""
        value=original(transport=httpx.MockTransport(receive),trust_env=False);clients.append(value);return value
    monkeypatch.setattr(httpx,'AsyncClient',factory)
    async def scenario():
        value=providers.TaskModelTransport()
        first=asyncio.create_task(value.response({'index':0},'https://model.invalid/v1','synthetic-private'))
        await started.wait()
        try:
            for index in range(1,33):await value.response({'index':index},'https://model.invalid/v1','synthetic-private')
            assert len(clients)==2 and not clients[0].is_closed,'仍在途的旧代被提前关闭'
            release.set();await first
            assert clients[0].is_closed,'旧代最后请求结束后未立即回收'
            assert value.retired_idle_clients==0
        finally:release.set();await value.aclose()
    asyncio.run(scenario());assert sorted(sent)==list(range(33))


def test_task_cancel_releases_retired_generation_without_replay(monkeypatch):
    """取消旧代在途请求要归还引用并回收，不能在新代重放被取消的原请求。"""
    clients=[];sent=[];original=httpx.AsyncClient;started=asyncio.Event()
    async def receive(request):
        """仅首个请求阻塞，后一个明确调用触发换代。"""
        index=json.loads(request.content)['index'];sent.append(index)
        if index==0:started.set();await asyncio.Event().wait()
        return httpx.Response(200,json={'ok':True})
    def factory(**kwargs):
        """客户端使用真实关闭标记，网络只有本例合成边界。"""
        value=original(transport=httpx.MockTransport(receive),trust_env=False);clients.append(value);return value
    monkeypatch.setattr(httpx,'AsyncClient',factory)
    async def scenario():
        value=providers.TaskModelTransport(client_request_limit=1)
        first=asyncio.create_task(value.response({'index':0},'https://model.invalid/v1','synthetic-private'))
        await started.wait()
        try:
            await value.response({'index':1},'https://model.invalid/v1','synthetic-private')
            first.cancel()
            with pytest.raises(asyncio.CancelledError):await first
            assert clients[0].is_closed,'取消后退役空池泄漏'
            assert value.retired_idle_clients==0
        finally:await value.aclose()
    asyncio.run(scenario());assert sent==[0,1]


def test_cancelled_classifier_waiter_does_not_close_running_thread(monkeypatch):
    """asyncio等待取消不等于同步模型线程结束，关闭必须等真实退出再释放依赖。"""
    from sqlalchemy import create_engine
    assert hasattr(providers.ProductionClassifier,'aclose'),'同步分类依赖缺少生命周期关闭'
    value=providers.ProductionClassifier(create_engine('sqlite://'))
    entered=threading.Event();release=threading.Event();closed=[]
    def decide(*args,**kwargs):
        """模拟同步SDK实际占用，屏障决定完成时刻而非sleep猜测。"""
        entered.set();assert release.wait(5);return 'late-result'
    class Dependency:
        """分类资源关闭不能发生在SDK仍使用同一连接时。"""
        def close(self):closed.append('decision')
    value._classification_models[True]=(object(),SimpleNamespace(_client=Dependency()),SimpleNamespace(_llm=SimpleNamespace()))
    monkeypatch.setattr(value,'_decide_owned',decide,raising=False)
    async def scenario():
        waiter=asyncio.create_task(asyncio.to_thread(value.decide_task,'合成问题','trace'))
        await asyncio.to_thread(entered.wait,2);assert entered.is_set()
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):await waiter
        closing=asyncio.create_task(value.aclose());await asyncio.sleep(0)
        assert not closing.done() and closed==[],'等待取消后提前释放后台线程连接'
        release.set();await asyncio.wait_for(closing,2);await value.aclose()
    try:asyncio.run(scenario())
    finally:release.set()
    assert closed==['decision']


@pytest.mark.parametrize('close_failure',[False,True])
def test_shared_model_partial_startup_closes_already_created_sync_client(monkeypatch,close_failure):
    """异步池构造失败时不能泄漏已建立的同步池，异常仍按原类型抛出。"""
    closed=[]
    class Sync:
        """记录先创建成功的同步资源。"""
        def __init__(self,**kwargs):pass
        def close(self):
            """清理也可能失败，但不能取代最初的第二池构造异常。"""
            closed.append(True)
            if close_failure:raise OSError('合成关闭错误')
    def fail(**kwargs):
        """仅模拟第二阶段构造失败，不发送网络请求。"""
        raise RuntimeError('合成初始化失败')
    monkeypatch.setattr(httpx,'Client',Sync);monkeypatch.setattr(httpx,'AsyncClient',fail)
    with pytest.raises(RuntimeError,match='合成初始化失败'):providers.SharedModelTransport()
    assert closed==[True],'初始化一半失败泄漏同步连接'


def test_resource_owner_closes_all_even_when_one_closer_fails():
    """关闭一个资源失败仍尝试剩余资源；再次关闭不重跑副作用，首个异常对调用方可见。"""
    api=resources();closed=[]
    class Owned:
        """显式登记的自有资源，不持有正文或用户身份。"""
        def __init__(self,name,fail=False):self.name=name;self.fail=fail
        async def aclose(self):
            """先登记关闭尝试，再模拟错误以核对其他资源仍释放。"""
            closed.append(self.name)
            if self.fail:raise RuntimeError('合成关闭失败')
    async def scenario():
        value=api.RuntimeResources('http://127.0.0.1:1')
        # 延迟创建属于正常行为；本场景明确建立两个池，再核查关闭失败时它们仍被回收。
        business,authority=value.business,value.authority
        value.own('a',Owned('a'));value.own('b',Owned('b',True))
        with pytest.raises(RuntimeError,match='合成关闭失败'):await value.aclose()
        await value.aclose()
        assert business.is_closed and authority.is_closed
    asyncio.run(scenario());assert closed==['b','a']


def test_app_uses_one_resource_owner_instead_of_double_closing_models():
    """正式装配的唯一owner负责所有池；旧属性仅兼容，不能同时再关一次。"""
    from fastapi.testclient import TestClient
    from service.app import create_app
    closed=[]
    class Owner:
        """记录唯一应用生命周期关闭入口。"""
        async def aclose(self):closed.append('owner')
    class Legacy:
        """兼容属性仍可查看，但实际关闭应交owner处理。"""
        async def aclose(self):closed.append('duplicate')
    with TestClient(create_app(engine=SimpleNamespace(resources=Owner(),task_model_transport=Legacy()),internal_secret='synthetic-secret')):pass
    assert closed==['owner'],'应用未使用唯一资源所有者或重复关闭'


@pytest.mark.parametrize('inside_loop',[False,True])
def test_build_failure_closes_registered_resources_and_preserves_original_error(monkeypatch,inside_loop):
    """生产装配后半段失败时必须释放前半段资源，不将关闭错误覆盖原配置错误。"""
    assert hasattr(providers,'_build_engine_owned'),'生产装配尚无可回收的资源所有权边界'
    closed=[]
    class Owned:
        """模拟启动时已建立但尚未接收业务的资源。"""
        async def aclose(self):closed.append(True)
    def fail(owner):
        """在实际装配边界登记资源后抛出原始异常。"""
        owner.own('partial',Owned());raise ValueError('合成预算配置错误')
    monkeypatch.setattr(providers,'_build_engine_owned',fail)
    def invoke():
        """兼容应用工厂可能在事件循环线程内被加载，失败资源仍须同步完成回收。"""
        with pytest.raises(ValueError,match='合成预算配置错误'):providers.build_engine()
    async def loop_invoke():
        """只改变构造入口所在环境，不将同步SDK假装成可取消异步操作。"""
        invoke()
    if inside_loop:asyncio.run(loop_invoke())
    else:invoke()
    assert closed==[True]


def test_classification_factory_partial_failure_closes_decision_client(monkeypatch):
    """重型池构造失败时，已创建的TypeSafe池仍须释放，原配置异常不被吞掉。"""
    import sys
    from node.base_node import intentRouterNode as factory
    closed=[]
    class Decision:
        """仅记录创建/关闭，不进行任何在线分类。"""
        def __init__(self,**kwargs):pass
        def close(self):closed.append(True)
    def fail(_mode):
        """模拟创建第二类依赖失败，确保不会只有成功返回的元组才有关闭责任。"""
        raise RuntimeError('合成重型池初始化失败')
    monkeypatch.setitem(sys.modules,'typesafe_sdk',SimpleNamespace(TypeSafeClient=Decision,RetryPolicy=lambda **kwargs:None))
    # 本例把 SDK 替换为关闭计数器，累计截止的真实网络装配在另一个用例验证。
    monkeypatch.setattr('service.sync_deadline.protect_typesafe_client',lambda client:client)
    monkeypatch.setenv('DASHSCOPE_API_KEY','synthetic-private')
    monkeypatch.setattr(factory,'_build_heavy_http_client',fail)
    with pytest.raises(RuntimeError,match='合成重型池初始化失败'):factory._build_model_dependencies(True)
    assert closed==[True],'分类工厂初始化一半失败泄漏TypeSafe池'


def test_shared_pool_never_keeps_cross_user_response_cookies():
    """内部服务只认逐次JWT；即使收到Set-Cookie也不得把用户甲Cookie带给用户乙。"""
    api=resources();sent=[]
    def receive(request):
        """第一响应尝试建立Cookie身份，第二请求必须仍无Cookie。"""
        sent.append(request.headers.get('Cookie'))
        return httpx.Response(200,json={},headers={'Set-Cookie':'identity=user-a; Path=/'})
    async def scenario():
        network=api.create_http_client('https://spring.invalid','business',transport=httpx.MockTransport(receive))
        try:
            await network.get('/a',headers={'Authorization':'Bearer synthetic-user-a'})
            await network.get('/b',headers={'Authorization':'Bearer synthetic-user-b'})
            assert not list(network.cookies.jar),'共享池保留了响应Cookie'
        finally:await network.aclose()
    asyncio.run(scenario());assert sent==[None,None]


@pytest.mark.parametrize('wrapper',[SpringToolClient,TaskAuthorityClient])
def test_borrowed_client_cannot_redirect_trusted_backend(wrapper):
    """客户端注入仅允许同一后端边界；地址不匹配须在发送JWT前拒绝。"""
    assert 'client' in inspect.signature(wrapper).parameters
    async def scenario():
        network=httpx.AsyncClient(base_url='https://different.invalid',trust_env=False)
        try:
            with pytest.raises(ValueError,match='地址'):wrapper('https://spring.invalid','synthetic-secret',client=network)
        finally:await network.aclose()
    asyncio.run(scenario())


def test_second_cancellation_during_retirement_does_not_retain_closed_generations(monkeypatch):
    """请求取消后清理又遇取消，独立关闭任务完成时仍须移除退役对象，不能越积越多。"""
    clients=[];original=httpx.AsyncClient
    entered=asyncio.Event();close_started=asyncio.Event();close_release=asyncio.Event();closed=asyncio.Event()
    async def receive(request):
        """首请求保持在途，第二明确请求触发换代。"""
        if json.loads(request.content)['index']==0:entered.set();await asyncio.Event().wait()
        return httpx.Response(200,json={'ok':True})
    def factory(**kwargs):
        """仅延迟旧代关闭，以屏障精确触发第二次取消。"""
        network=original(transport=httpx.MockTransport(receive),trust_env=False);clients.append(network)
        if len(clients)==1:
            close=network.aclose
            async def delayed_close():
                """记录关闭真实完成；资源列表应随独立任务完成同步回收。"""
                close_started.set();await close_release.wait();await close();closed.set()
            network.aclose=delayed_close
        return network
    monkeypatch.setattr(httpx,'AsyncClient',factory)
    async def scenario():
        value=providers.TaskModelTransport(client_request_limit=1)
        first=asyncio.create_task(value.response({'index':0},'https://model.invalid/v1','synthetic-private'))
        await entered.wait();await value.response({'index':1},'https://model.invalid/v1','synthetic-private')
        first.cancel();await close_started.wait();first.cancel()
        with pytest.raises(asyncio.CancelledError):await first
        close_release.set();await closed.wait();await asyncio.sleep(0)
        try:assert value._retired==[],'关闭等待被再次取消后仍持有空退役池对象'
        finally:await value.aclose()
    asyncio.run(scenario())


@pytest.fixture
def keepalive_server():
    """启动本任务真实TCP服务，记录连接与峰值；仅接收合成请求，结束必释放阻塞与线程。"""
    import socket
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    state={'ports':{},'requests':{},'active':0,'peak':0,'lock':threading.Lock(),'full':threading.Event(),'release':threading.Event()}
    _,faq=tool_case('query_faq')
    class Server(ThreadingHTTPServer):
        """加大监听积压，32并发测试不能被系统默认五个监听排队误导。"""
        request_queue_size=128
        daemon_threads=True
    class Handler(BaseHTTPRequestHandler):
        """HTTP/1.1长度信封保持TCP连接；普通日志不保存JWT和正文。"""
        protocol_version='HTTP/1.1'
        def do_POST(self):
            """消耗本次请求体后处理，未消耗的字节不能污染下一次keep-alive请求。"""
            self.rfile.read(int(self.headers.get('Content-Length','0')));self.do_GET()
        def do_GET(self):
            """按固定合成路径记录连接；hold仅用于控制真实业务池饱和，不发业务写。"""
            self.connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
            with state['lock']:
                state['ports'].setdefault(self.path,set()).add(self.client_address[1])
                state['requests'][self.path]=state['requests'].get(self.path,0)+1
                if self.path=='/hold':
                    state['active']+=1;state['peak']=max(state['peak'],state['active'])
                    if state['active']==32:state['full'].set()
            if self.path=='/hold':
                state['release'].wait(10)
                with state['lock']:state['active']-=1
            value={'schemaVersion':'1.1','ok':True,'data':faq,'error':None} if self.path.endswith('/query_faq') else {'ok':True}
            encoded=json.dumps(value).encode();self.send_response(200)
            # 模拟已升级知识工具实例；连接复用测试不应被缺能力协议提前拒绝。
            if self.path.endswith('/query_faq'):self.send_header('X-Knowledge-Authority','delivery-v1')
            self.send_header('Content-Length',str(len(encoded)));self.end_headers();self.wfile.write(encoded)
        def log_message(self,*args):
            """测试证据仅保留安全计数，禁止自动打印认证或业务正文。"""
    server=Server(('127.0.0.1',0),Handler)
    worker=threading.Thread(target=lambda:server.serve_forever(poll_interval=.01),daemon=True);worker.start()
    try:yield f'http://127.0.0.1:{server.server_port}',state
    finally:
        state['release'].set();server.shutdown();server.server_close();worker.join(timeout=2)
        assert not worker.is_alive(),'本任务TCP服务没有结束'


def test_real_http_tool_and_authority_reuse_two_separate_connections(keepalive_server):
    """真实TCP观察同类两请求各复用一条连接；两类池连接身份不同，不能用Mock代替。"""
    api=resources();base,state=keepalive_server
    async def scenario():
        owner=api.RuntimeResources(base)
        tools=SpringToolClient(base,'synthetic-secret',client=owner.business)
        authority=TaskAuthorityClient(base,'synthetic-secret',client=owner.authority)
        payload,_=tool_case('query_faq')
        try:
            for index in range(2):
                await tools.invoke('query_faq',payload,run_request(str(index)),'faq')
                assert await authority.call('POST','/authority','u',body={'index':index})=={'ok':True}
        finally:await owner.aclose()
    asyncio.run(scenario())
    business=state['ports']['/internal/v1/tools/query_faq'];authority=state['ports']['/authority']
    assert len(business)==len(authority)==1 and business.isdisjoint(authority)


def test_real_business_pool_saturation_leaves_authority_pool_available(keepalive_server):
    """32个真实在途业务占满默认池，第33个等待时管理核查仍可完成；不占用其他任务服务。"""
    api=resources();base,state=keepalive_server
    async def scenario():
        owner=api.RuntimeResources(base)
        tasks=[asyncio.create_task(owner.business.get('/hold')) for _ in range(32)]
        try:
            assert await asyncio.to_thread(state['full'].wait,5),'真实业务池未达到32在途'
            extra=asyncio.create_task(owner.business.get('/hold'));tasks.append(extra)
            authority=TaskAuthorityClient(base,'synthetic-secret',client=owner.authority)
            assert await asyncio.wait_for(authority.call('GET','/authority','u'),2)=={'ok':True}
            assert not extra.done(),'业务第33个调用越过32连接限制'
            state['release'].set()
            replies=await asyncio.gather(*tasks);assert all(reply.status_code==200 for reply in replies)
        finally:
            state['release'].set();await asyncio.gather(*tasks,return_exceptions=True);await owner.aclose()
    asyncio.run(scenario())
    # 同时上限不等于整个测试的累计端口数；16个空闲限额会正常淘汰连接并重新建连。
    assert state['peak']==32 and state['ports']['/hold'].isdisjoint(state['ports']['/authority'])


def test_real_model_transport_65_requests_rotates_three_connections_without_replay(keepalive_server,monkeypatch):
    """真实本机HTTP跨越第33/65次轮换，三代各复用连接，旧代立即回收且原请求总数仍65。"""
    base,state=keepalive_server;monkeypatch.delenv('MODEL_HTTP_PROXY',raising=False)
    async def scenario():
        value=providers.TaskModelTransport();generations=[]
        try:
            for index in range(65):
                assert await value.response({'index':index},base,'synthetic-private')=={'ok':True}
                if value._current not in generations:generations.append(value._current)
                assert value.retired_idle_clients==0
            assert len(generations)==3 and all(g.client.is_closed for g in generations[:2])
        finally:await value.aclose()
        assert all(g.client.is_closed for g in generations)
    asyncio.run(scenario())
    assert len(state['ports']['/chat/completions'])==3 and state['requests']['/chat/completions']==65
