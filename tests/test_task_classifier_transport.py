"""AG03分类传输回归：新受理限制等待和SDK重试，保留三层分类及历史默认行为。

前两项只替代外部TypeSafe和OpenAI网络，构造真实编排器、策略和重型适配器。
第三项使用本任务原生MySQL夹具核对受理入口接线和持久决策；不调用真实模型或
领域业务工具。组件结果不代表在线模型准确率，真实模型结果由TL09另行记录。
"""
import asyncio,inspect,sys,time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import httpx,pytest
from tests.task_test_support import task_case


def test_production_classifier_reuses_one_model_dependency_set_per_transport_mode(monkeypatch):
    """同一服务的并发分类应按传输模式复用客户端，同时保持新旧超时策略隔离。"""
    from sqlalchemy import create_engine
    from node.base_node import intentRouterNode as factory
    from service.providers import ProductionClassifier

    calls=[]
    def build(task_model_limits=False):
        """放大并发首次初始化窗口，并为每种模式返回可按身份核对的依赖对象。"""
        calls.append(task_model_limits);time.sleep(0.02)
        return object(),object(),object()
    monkeypatch.setattr(factory,'_build_model_dependencies',build,raising=False)
    classifier=ProductionClassifier(create_engine('sqlite://'))

    # 八个同时到达的 2.2 受理只能建立一套有限时、无重试客户端，不能各自重新握手。
    with ThreadPoolExecutor(max_workers=8) as pool:
        bounded=list(pool.map(lambda _:classifier._classification_dependencies(True),range(8)))
    assert calls==[True]
    assert all(value is bounded[0] for value in bounded)

    # 历史入口使用另一套默认传输依赖；它自身也在服务生命周期内只初始化一次。
    legacy_first=classifier._classification_dependencies(False)
    legacy_second=classifier._classification_dependencies(False)
    assert calls==[True,False]
    assert legacy_first is legacy_second and legacy_first is not bounded[0]


def test_heavy_classifier_http_client_ignores_generic_proxy_and_keeps_explicit_model_proxy(monkeypatch):
    """重型分类只能读取专用模型代理，不能继承开发机通用代理造成间歇断链。"""
    import httpx
    from node.base_node import intentRouterNode as factory

    created=[]
    class Client:
        """记录连接参数；本例只验证装配，不建立真实网络连接。"""
        def __init__(self,**kwargs):created.append(kwargs)
    monkeypatch.setattr(httpx,'Client',Client)
    # 本例只记录装配参数，真实网络后端的累计截止由独立 TCP 滴流用例验证。
    monkeypatch.setattr('service.sync_deadline.protect_sync_client',lambda client:client)
    monkeypatch.setenv('HTTP_PROXY','http://generic-proxy.example.invalid')
    monkeypatch.setenv('HTTPS_PROXY','http://generic-proxy.example.invalid')
    monkeypatch.delenv('MODEL_HTTP_PROXY',raising=False)

    factory._build_heavy_http_client(True)
    assert created[-1]['trust_env'] is False and created[-1]['proxy'] is None
    assert created[-1]['timeout']==25

    # 只有显式部署的模型专用代理可以进入客户端；历史模式保留 OpenAI 默认的600秒等待。
    monkeypatch.setenv('MODEL_HTTP_PROXY','http://model-proxy.example.invalid')
    factory._build_heavy_http_client(False)
    assert created[-1]['trust_env'] is False
    assert created[-1]['proxy']=='http://model-proxy.example.invalid'
    assert created[-1]['timeout']==600


@pytest.mark.parametrize('task_limits',[True,False])
def test_task_classifier_limits_sdk_wait_and_hidden_retry_without_changing_fallback(monkeypatch,task_limits):
    """任务网络失败只发送一次重型请求并走范围外兜底；旧调用保留原SDK默认配置。"""
    from node.base_node import intentRouterNode as factory
    from langchain_openai import ChatOpenAI
    observed={};requests=[]
    class DecisionClient:
        """记录外部客户端装配；故意使第二层失败以进入实际重型适配器。"""
        def __init__(self,**kwargs):observed['decision']=kwargs
        def system_one(self,**kwargs):raise RuntimeError('synthetic-decision-failure')
    class RetryPolicy:
        """仅记录显式重试策略；无此参数时真实装配必须保持历史默认。"""
        def __init__(self,**kwargs):self.values=kwargs
    class Local:
        """固定未命中，不能使用测试输入绕过第二层与第三层。"""
        def classify(self,query):return None
    class Audit:
        """本例不连接数据库，审计副作用不是网络超时验证的目标。"""
        def save(self,*args,**kwargs):pass
    def receive(request):
        """实际OpenAI客户端收到服务异常；请求数量揭示是否存在SDK隐藏重试。"""
        requests.append(request)
        return httpx.Response(500,json={'error':{'message':'synthetic-service-error','type':'server_error'}})
    heavy_http=httpx.Client(transport=httpx.MockTransport(receive))
    monkeypatch.setattr(factory,'_build_heavy_http_client',lambda _task_limits:heavy_http,raising=False)
    def heavy(**kwargs):
        """保留真实SDK序列化和重试，仅替代最外层HTTP并记录正式参数。"""
        observed['heavy']=dict(kwargs)
        # 正式装配传入的客户端已经替换为本地 MockTransport，不触发任何在线请求。
        return ChatOpenAI(**kwargs)
    monkeypatch.setitem(sys.modules,'typesafe_sdk',SimpleNamespace(TypeSafeClient=DecisionClient,RetryPolicy=RetryPolicy))
    # 决策 SDK 是此例显式替身；真实 SDK 的传输装配另有本机 TCP 覆盖。
    monkeypatch.setattr('service.sync_deadline.protect_typesafe_client',lambda client:client)
    monkeypatch.setenv('DASHSCOPE_API_KEY','synthetic-private')
    # 组件只使用合成模型与端点，不能依赖开发机是否加载真实部署环境或泄漏真实密钥。
    monkeypatch.setattr(factory,'QWEN_NAME','synthetic-model')
    monkeypatch.setattr(factory,'QWEN_KEY','synthetic-private')
    monkeypatch.setattr(factory,'QWEN_URL','https://model.example.invalid/v1')
    import langchain_openai
    monkeypatch.setattr(langchain_openai,'ChatOpenAI',heavy)
    assert 'task_model_limits' in inspect.signature(factory._build_orchestrator).parameters,'装配器尚未提供任务分类传输限制'
    router=factory._build_orchestrator(audit_repository=Audit(),local_classifier=Local(),task_model_limits=task_limits)
    if task_limits:
        assert observed['decision']['timeout']==8 and observed['decision']['retry'].values=={'max_retries':0}
        assert observed['heavy']['timeout']==25 and observed['heavy']['max_retries']==0
        result=router.decide('合成读取请求')
        assert result.intent=='out_of_scope' and len(requests)==1,'失败不能在用户请求内自动重放重型模型'
    else:
        assert 'timeout' not in observed['decision'] and 'retry' not in observed['decision']
        assert 'timeout' not in observed['heavy'] and 'max_retries' not in observed['heavy']
    # 分类任务采用确定性采样；相同候选不能因生成温度在单目标与 composite 间漂移。
    assert observed['heavy']['temperature']==0 and observed['heavy']['streaming'] is False
    assert observed['heavy']['http_client'] is heavy_http


def test_task_coordinator_uses_task_classifier_entry_when_available(task_case):
    """正式受理必须选专属传输入口；仅给旧分类器增加限制但未接线不能算修复。"""
    from tests.test_task_input_api import coordinator,payload
    from service.task_inputs import TaskInputRequest
    c=task_case;engine,counts=coordinator(c);called=[]
    original=engine.classifier.decide
    def bounded(*args,**kwargs):
        """记录专属入口并继续原合成分类结果，不替代受理归属与持久回执。"""
        called.append('task');return original(*args,**kwargs)
    def legacy(*args,**kwargs):
        """旧入口仍可返回同类别，但不能成为新的任务受理链路所用入口。"""
        called.append('legacy');return original(*args,**kwargs)
    engine.classifier.decide_task=bounded;engine.classifier.decide=legacy
    result=asyncio.run(engine.task_inputs.interpret(TaskInputRequest.model_validate(payload(c))))
    assert result['action']=='insert' and result['intent']=='store_info'
    assert called==['task'],'新受理尚未选择有界分类入口'
