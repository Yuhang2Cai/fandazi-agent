"""任务模型传输配置：显式模型代理只改变连接路径，不改请求、认证、预算或单次调用语义。"""
import asyncio
import httpx
import pytest
from service import providers


@pytest.mark.parametrize('proxy',[None,'http://127.0.0.1:7897'])
def test_shared_execution_model_transport_ignores_generic_proxy_and_closes(monkeypatch,proxy):
    """Planner、抽槽和摘要共用模型只能读取专用代理，并在服务退出时释放两类客户端。

    该回归覆盖 AG05 性能 r14：分类已成功后，DAG Planner 曾继承桌面通用代理并稳定
    断链。测试只核对连接装配和生命周期，不发送模型请求，也不把合成结果当在线证据。
    """
    created=[];closed=[]
    class SyncClient:
        """记录同步客户端参数，模拟 OpenAI SDK 持有的同步连接池。"""
        def __init__(self,**kwargs):created.append(('sync',kwargs))
        def close(self):closed.append('sync')
    class AsyncClient:
        """记录异步客户端参数，模拟 Planner 实际使用的异步连接池。"""
        def __init__(self,**kwargs):created.append(('async',kwargs))
        async def aclose(self):closed.append('async')
    monkeypatch.setattr(httpx,'Client',SyncClient)
    monkeypatch.setattr(httpx,'AsyncClient',AsyncClient)
    monkeypatch.setenv('HTTP_PROXY','http://generic-proxy.example.invalid:9000')
    monkeypatch.setenv('HTTPS_PROXY','http://generic-proxy.example.invalid:9000')
    if proxy is None:monkeypatch.delenv('MODEL_HTTP_PROXY',raising=False)
    else:monkeypatch.setenv('MODEL_HTTP_PROXY',proxy)

    assert hasattr(providers,'SharedModelTransport'),'共享执行模型尚未隔离通用代理'
    transport=providers.SharedModelTransport()
    options=transport.model_options()
    assert options=={
        'http_client':transport.http_client,
        'http_async_client':transport.http_async_client,
    }
    assert [kind for kind,_ in created]==['sync','async']
    for _,kwargs in created:
        assert kwargs['trust_env'] is False and kwargs['proxy']==proxy
        assert kwargs['timeout']==600 and kwargs['limits'].keepalive_expiry==120
    asyncio.run(transport.aclose());asyncio.run(transport.aclose())
    assert closed==['sync','async'],'连接池必须幂等关闭且不能泄漏到下一轮验收'


@pytest.mark.parametrize('invalid',[True,False])
def test_task_interpretation_rejection_logs_only_stable_diagnostic_fields(caplog,invalid):
    """非法状态须留下可关联拒绝码，不能泄漏用户原文或模型材料；合法结果不记拒绝。

    只替代远程模型响应，实际请求包装、类内校验和日志执行生产实现，防止真实
    链路只留下new_goal_invalid而无法区分结构错误与低置信度。
    """
    import hashlib,json,logging
    from tests.test_context_interpretation import Model,output
    from tests.test_context_session import settings
    from tests.test_coreference_rules import snapshot
    from conversation.session import ContextSession
    query='查询本人可退款团购券'
    value=output(purpose_evidence=query,slots={'status':'REFUNDABLE'} if invalid else {})
    async def invoke(wire):
        """返回明确的合成非法枚举或合法查询，禁止发网络与业务请求。"""
        return json.dumps(value,ensure_ascii=False)
    session=ContextSession(snapshot([]),'run',settings(window_tokens=200000),task_run_ids={'run'})
    with caplog.at_level(logging.WARNING,logger='service.providers'):
        result=asyncio.run(providers.ModelExtractor(Model(value),invoke).interpret(query,{},'refund_after_sale',session))
    records=[row.getMessage() for row in caplog.records if row.name=='service.providers']
    if invalid:
        assert result['status']=='invalid' and result['reasonCode']=='invalid_structure'
        assert len(records)==1,'类内解释拒绝必须留下单条稳定诊断'
        assert 'reason=invalid_structure' in records[0] and hashlib.sha256(query.encode()).hexdigest() in records[0]
        assert query not in records[0] and 'REFUNDABLE' not in records[0],'诊断不能保存模型原始材料'
    else:
        assert result['status']=='ready' and records==[]


@pytest.mark.parametrize('failure',[False,True])
def test_task_slot_interpretation_uses_one_bounded_wire_without_sdk_fallback(failure):
    """2.2类内解释原预算请求只发一次并由严格Schema约束；超时不能退回无界SDK。"""
    import json
    from tests.test_context_interpretation import Model,output
    from tests.test_context_session import settings
    from tests.test_coreference_rules import snapshot
    from conversation.session import ContextSession
    model=Model(output());extractor=providers.ModelExtractor(model);sent=[]
    async def invoke(wire):
        """仅替代模型传输，保留正式render及严格解释校验；故意超时防止隐藏SDK再次调用。"""
        sent.append(wire)
        if failure:raise TimeoutError('synthetic-timeout')
        return json.dumps(output(),ensure_ascii=False)
    extractor.task_model_invoke=invoke
    session=ContextSession(snapshot([]),'run',settings(window_tokens=200000),task_run_ids={'run'})
    async def scenario():
        if failure:
            with pytest.raises(TimeoutError):await extractor.interpret('查询',{},'refund_after_sale',session)
        else:
            result=await extractor.interpret('查询',{},'refund_after_sale',session)
            assert result['status']=='ready' and result['purpose']=='query'
    asyncio.run(scenario())
    assert len(sent)==1 and model.calls==[],'2.2类内解释必须使用唯一有界传输，禁止SDK兜底'
    assert sent[0]['max_tokens']==200
    response_format=sent[0]['response_format']
    assert response_format['type']=='json_schema','宽松JSON对象会让偶发字段错误落到业务澄清'
    descriptor=response_format['json_schema']
    assert descriptor['name']=='task_interpretation' and descriptor['strict'] is True
    schema=descriptor['schema']
    assert schema['additionalProperties'] is False
    assert set(schema['required'])=={
        'purpose','purpose_evidence','confidence','turn_role','slots','candidates',
        'capability_gap','unsupported_conditions',
    }
    assert sent[0]['messages'] and session.observations


def test_task_slot_missing_transport_fails_closed_but_legacy_keeps_sdk():
    """2.2缺正式装配不能静默走旧SDK；2.1保持原模型调用和解析行为。"""
    from tests.test_context_interpretation import Model,output
    from tests.test_context_session import settings
    from tests.test_coreference_rules import snapshot
    from conversation.session import ContextSession
    model=Model(output());extractor=providers.ModelExtractor(model)
    task=ContextSession(snapshot([]),'run',settings(window_tokens=200000),task_run_ids={'run'})
    with pytest.raises(ValueError,match='任务类内解释传输尚未装配'):
        asyncio.run(extractor.interpret('查询',{},'refund_after_sale',task))
    assert model.calls==[]
    async def forbidden(wire):
        """即使部署同时挂载2.2传输，旧协议仍不能被切换到新通道。"""
        raise AssertionError('旧协议误用了2.2传输')
    extractor.task_model_invoke=forbidden
    legacy=ContextSession(snapshot([]),'run',settings(window_tokens=200000))
    result=asyncio.run(extractor.interpret('查询',{},'refund_after_sale',legacy))
    assert result['status']=='ready' and len(model.calls)==1


def test_transport_total_deadline_cancels_once_and_next_explicit_call_can_work(monkeypatch):
    """35秒总预算包含连接和读体；取消不重试，下一次明确调用仍可使用同一客户端。"""
    deadlines=[];sent=[];original_client=httpx.AsyncClient;original_timeout=asyncio.timeout
    def deadline(seconds):
        """缩短测试时钟并保留正式期限参数，避免用35秒实际等待验证边界。"""
        deadlines.append(seconds);return original_timeout(.005)
    async def receive(request):
        """第一次模拟永不返回的读体，第二次只响应新请求，不重放旧正文。"""
        sent.append(request)
        if len(sent)==1:await asyncio.Event().wait()
        return httpx.Response(200,json={'ok':True})
    monkeypatch.setattr(asyncio,'timeout',deadline)
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:original_client(transport=httpx.MockTransport(receive),trust_env=False))
    async def scenario():
        transport=providers.TaskModelTransport()
        try:
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(transport.response({'index':0},'https://model.example.invalid/v1','synthetic-private'),timeout=.05)
            assert deadlines==[35],'任务模型缺少覆盖完整请求的35秒总时限'
            assert len(sent)==1
            assert await transport.response({'index':1},'https://model.example.invalid/v1','synthetic-private')=={'ok':True}
        finally:await transport.aclose()
    asyncio.run(scenario())
    assert deadlines==[35,35] and len(sent)==2


def test_owned_transport_reuses_connections_and_closes_without_replaying(monkeypatch):
    """多个明确模型调用复用客户端，但每次仍只发原请求；关闭后拒绝新调用且不重复关闭连接。"""
    assert hasattr(providers,'TaskModelTransport'),'任务模型尚未按服务生命周期复用连接'
    observed=[];sent=[];clients=[];original=httpx.AsyncClient
    def receive(request):
        """只模拟外部HTTP，保留两次不同正文，防止连接复用误变为模型结果缓存。"""
        import json
        sent.append(json.loads(request.content));return httpx.Response(200,json={'choices':[]})
    def factory(**kwargs):
        """记录真实客户端构造次数；保持正式HTTP序列化与资源关闭行为。"""
        observed.append(kwargs);value=original(transport=httpx.MockTransport(receive),trust_env=False);clients.append(value);return value
    monkeypatch.setattr(httpx,'AsyncClient',factory)
    async def scenario():
        transport=providers.TaskModelTransport()
        for index in range(2):await transport.response({'index':index},'https://model.example.invalid/v1','synthetic-private')
        await transport.aclose();await transport.aclose()
        with pytest.raises(RuntimeError):await transport.response({'index':2},'https://model.example.invalid/v1','synthetic-private')
    asyncio.run(scenario())
    assert len(observed)==1 and observed[0]['limits'].keepalive_expiry==120
    assert sent==[{'index':0},{'index':1}] and clients[0].is_closed


def test_owned_transport_rotates_bounded_clients_without_retrying_requests(monkeypatch):
    """连接池达到固定上限轮换，所有原请求各发送一次；AG06要求空退役池及时关闭。"""
    sent=[];clients=[];original=httpx.AsyncClient
    def receive(request):
        """记录实际请求序号，证明连接轮换没有重放边界前后的任何请求。"""
        import json
        sent.append(json.loads(request.content)['index'])
        return httpx.Response(200,json={'ok':True})
    def factory(**kwargs):
        """每次池轮换创建独立真实客户端，网络层使用合成传输避免访问外部服务。"""
        value=original(transport=httpx.MockTransport(receive),trust_env=False);clients.append(value);return value
    monkeypatch.setattr(httpx,'AsyncClient',factory)
    async def scenario():
        transport=providers.TaskModelTransport(client_request_limit=2)
        for index in range(5):
            assert await transport.response({'index':index},'https://model.example.invalid/v1','synthetic-private')=={'ok':True}
        # 本例全部按序完成，旧池已无在途引用，应立即回收；仍在途保护由AG06屏障用例另验。
        assert len(clients)==3 and all(client.is_closed for client in clients[:2]) and not clients[2].is_closed
        await transport.aclose()
    asyncio.run(scenario())
    assert sent==[0,1,2,3,4] and all(client.is_closed for client in clients)


def test_app_shutdown_closes_owned_model_transport_once():
    """实际应用生命周期释放模型连接；关闭不调用工具、不发送补偿模型请求，也适用于从未调用模型的服务。"""
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from service.app import create_app
    closed=[]
    class Transport:
        """只记录资源关闭，业务网络和数据持久层均未注入本例。"""
        async def aclose(self):closed.append(True)
    with TestClient(create_app(engine=SimpleNamespace(task_model_transport=Transport()),internal_secret='synthetic-secret')):
        assert closed==[]
    assert closed==[True],'应用退出必须关闭唯一模型传输资源'


def test_app_shutdown_closes_task_and_shared_model_transports_once():
    """应用退出须同时释放任务专用池和共享执行池，避免验收重启后遗留旧代理连接。"""
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from service.app import create_app
    closed=[]
    class Transport:
        """按名称记录幂等关闭；测试不建立模型、工具或数据库连接。"""
        def __init__(self,name):self.name=name
        async def aclose(self):closed.append(self.name)
    engine=SimpleNamespace(
        task_model_transport=Transport('task'),
        shared_model_transport=Transport('shared'),
    )
    with TestClient(create_app(engine=engine,internal_secret='synthetic-secret')):
        assert closed==[]
    assert closed==['task','shared'],'两个模型传输都必须随同一应用生命周期关闭一次'


@pytest.mark.parametrize('fail_first',[False,True])
def test_shared_transport_concurrency_or_explicit_recovery_has_no_hidden_retry(monkeypatch,fail_first):
    """并发首次请求只建一个客户端；首次网络失败只能由下一次明确调用继续，不能内部重放。"""
    sent=[];created=[];original=httpx.AsyncClient
    async def receive(request):
        """在真正异步边界让请求交错；请求计数是传输次数，不把失败删除或当成有效答案。"""
        sent.append(request)
        if fail_first and len(sent)==1:raise httpx.ConnectError('synthetic-failure',request=request)
        await asyncio.sleep(0)
        return httpx.Response(200,json={'ok':True})
    def factory(**kwargs):
        """唯一客户端持有MockTransport，其余序列化和关闭保持正式实现。"""
        created.append(kwargs);return original(transport=httpx.MockTransport(receive),trust_env=False)
    monkeypatch.setattr(httpx,'AsyncClient',factory)
    async def scenario():
        transport=providers.TaskModelTransport()
        try:
            if fail_first:
                with pytest.raises(httpx.ConnectError):await transport.response({'index':0},'https://model.example.invalid/v1','synthetic-private')
                assert len(sent)==1
                assert await transport.response({'index':1},'https://model.example.invalid/v1','synthetic-private')=={'ok':True}
            else:
                await asyncio.gather(*(transport.response({'index':i},'https://model.example.invalid/v1','synthetic-private') for i in range(2)))
        finally:await transport.aclose()
    asyncio.run(scenario())
    assert len(created)==1 and len(sent)==2


@pytest.mark.parametrize('proxy',[None,'http://127.0.0.1:7897'])
def test_task_model_uses_only_explicit_proxy_and_one_original_request(monkeypatch,proxy):
    """环境通用代理不能悄然影响模型；专用配置须原样传给客户端，完整请求只发一次。"""
    assert hasattr(providers,'task_model_response'),'任务模型缺少显式专用代理入口'
    if proxy is None:monkeypatch.delenv('MODEL_HTTP_PROXY',raising=False)
    else:monkeypatch.setenv('MODEL_HTTP_PROXY',proxy)
    monkeypatch.setenv('HTTPS_PROXY','http://unrelated.invalid:9000')
    observed=[];requests=[];original=httpx.AsyncClient
    def receive(request):
        """仅替代外部HTTP，本地核对实际请求及返回包装；不把此组件计为在线模型成功。"""
        requests.append(request)
        return httpx.Response(200,json={'choices':[{'message':{'content':'{"synthetic":true}'}}],'usage':{'total_tokens':1},'model':'synthetic-model'})
    def client(**kwargs):
        """记录连接配置后由真正httpx客户端构造请求，测试传输不联网或暴露凭据。"""
        observed.append(kwargs)
        return original(transport=httpx.MockTransport(receive),trust_env=False,
                        event_hooks=kwargs.get('event_hooks'))
    monkeypatch.setattr(httpx,'AsyncClient',client)
    wire={'model':'synthetic-model','messages':[{'role':'user','content':'合成问题'}],'max_tokens':32}
    body=asyncio.run(providers.task_model_response(wire,'https://model.example.invalid/v1','synthetic-private'))
    # AG08先收紧请求余额再执行AG07观测；原代理/默认超时/完整请求和调用次数断言均保留。
    assert observed==[dict(timeout=35,trust_env=False,proxy=proxy,
                          event_hooks={'request':[providers.limit_async_http_timeout,providers.async_model_request_hook]})]
    assert len(requests)==1
    assert str(requests[0].url)=='https://model.example.invalid/v1/chat/completions'
    assert requests[0].headers['Authorization']=='Bearer synthetic-private'
    import json
    assert json.loads(requests[0].content)==wire and body['model']=='synthetic-model'


def test_task_model_connection_failure_does_not_retry_or_change_endpoint(monkeypatch):
    """连接失败须交原澄清边界；不能换代理、端点或隐式重试造成重复归属调用。"""
    monkeypatch.delenv('MODEL_HTTP_PROXY',raising=False)
    calls=[];original=httpx.AsyncClient
    def receive(request):
        """故意触发传输异常，核对唯一请求仍是原官方端点形式。"""
        calls.append(str(request.url))
        raise httpx.ConnectError('synthetic-connection-error',request=request)
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(receive),trust_env=False))
    with pytest.raises(httpx.ConnectError):
        asyncio.run(providers.task_model_response({'model':'synthetic'},'https://model.example.invalid/v1','synthetic-private'))
    assert calls==['https://model.example.invalid/v1/chat/completions']
