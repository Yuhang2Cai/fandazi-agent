"""CC-09 原句路由接入测试：整句命中不读取上下文，快/重模型共享同一不可变快照。"""
import inspect
import pytest
from intent.models import ModelDecision
from intent.orchestrator import IntentDecisionOrchestrator
from intent.policy import DecisionPolicy
from tests.test_intent_orchestrator import FakeClassifier,FakeAuditRepository,model_result


def test_exact_rule_hit_never_calls_supplier_or_rewrites_query():
    """本地层只收原句，命中不读账本/预算/模型；即使供应器故障也不影响确定规则。"""
    assert 'context_supplier' in inspect.signature(IntentDecisionOrchestrator.decide).parameters,'CC-09 尚未接入延迟上下文'
    local=FakeClassifier(model_result('greeting',1));fast=FakeClassifier();heavy=FakeClassifier();calls=[]
    router=IntentDecisionOrchestrator(local,fast,heavy,DecisionPolicy(.8,.1),FakeAuditRepository(),'synthetic-version')
    def supplier():
        """命中规则后不得调用这个故障供应器。"""
        calls.append('read');raise RuntimeError('synthetic')
    result=router.decide(' 你好！ ','trace',context_supplier=supplier)
    assert result.intent=='greeting' and calls==[] and fast.calls==heavy.calls==0


def test_context_read_once_and_same_object_reaches_fast_and_heavy():
    """规则未中才读一次，快模型低可信转重型时不能换快照，也不能改原句重跑本地。"""
    assert 'context_supplier' in inspect.signature(IntentDecisionOrchestrator.decide).parameters,'CC-09 尚未接入延迟上下文'
    context=object();seen=[];reads=[];local=FakeClassifier()
    class Model:
        """明确记录原句及上下文身份，返回受控置信度触发既有重型兜底。"""
        def __init__(self,confidence):
            """保存本层置信度，不修改既有门槛。"""
            self.confidence=confidence
        def classify(self,query,context=None):
            """记录当前调用同一个只读对象，不生成补全句参与分类。"""
            seen.append((query,context));return model_result('store_info',self.confidence)
    router=IntentDecisionOrchestrator(local,Model(.5),Model(.9),DecisionPolicy(.8,.1),FakeAuditRepository(),'synthetic-version')
    def supplier():
        """一次返回固定快照对象，不能在重型兜底再读数据库。"""
        reads.append('read');return context
    result=router.decide('那家几点关门','trace',context_supplier=supplier)
    assert result.intent=='store_info' and reads==['read'] and local.calls==1
    assert seen==[('那家几点关门',context),('那家几点关门',context)]


def test_raw_query_audit_includes_fixed_context_reference():
    """审计保留原句，并关联本轮固定版本及解析来源，不能把上下文补全句写成用户输入。"""
    from conversation.session import ContextSession
    from tests.test_context_session import settings
    from tests.test_coreference_rules import snapshot
    session=ContextSession(snapshot([]),'run',settings(),current_source_id='current-source')
    class Model:
        """仅替代分类网络，审计和固定快照仍走生产代码。"""
        def classify(self,query,context=None):
            """返回唯一标签，不把上下文改写成新原句。"""
            return model_result('store_info',.9)
    audit=FakeAuditRepository();router=IntentDecisionOrchestrator(FakeClassifier(),Model(),FakeClassifier(),DecisionPolicy(.8,.1),audit,'synthetic-version')
    router.decide('那家几点关门','trace',context_supplier=lambda:session)
    _,raw,metadata=audit.decisions[0]
    assert raw=='那家几点关门' and metadata['context_reference']['context_version']==5
    assert metadata['context_reference']['source_id']=='current-source'


def test_required_context_supplier_failure_stops_before_model():
    """所需来源失败不能伪装完整历史或偷偷把补全句送回本地层，留给引擎可恢复澄清。"""
    assert 'context_supplier' in inspect.signature(IntentDecisionOrchestrator.decide).parameters,'CC-09 尚未接入延迟上下文'
    local=FakeClassifier();fast=FakeClassifier();heavy=FakeClassifier()
    router=IntentDecisionOrchestrator(local,fast,heavy,DecisionPolicy(.8,.1),FakeAuditRepository(),'synthetic-version')
    def supplier():
        """模拟可信账本不可用，不把故障字符串写入审计或模型输入。"""
        raise RuntimeError('synthetic')
    with pytest.raises(Exception,match='上下文'):
        router.decide('第二个','trace',context_supplier=supplier)
    assert fast.calls==heavy.calls==0 and local.calls==1


def test_budget_failure_is_not_swallowed_as_model_error_or_out_of_scope():
    """真实预算拒绝必须返回可恢复上下文错误，不能改成范围外或继续发另一模型请求。"""
    from conversation.session import ContextUnavailable
    class Fast:
        """只模拟渲染阶段的预算失败，重型模型不应收到调用。"""
        def classify(self,query,context=None):
            """在模型发送前拒绝本轮必要材料。"""
            raise ContextUnavailable('必要上下文超限')
    heavy=FakeClassifier(model_result('store_info',.9))
    router=IntentDecisionOrchestrator(FakeClassifier(),Fast(),heavy,DecisionPolicy(.8,.1),FakeAuditRepository(),'synthetic-version')
    with pytest.raises(ContextUnavailable):router.decide('第二个','trace',context_supplier=lambda:object())
    assert heavy.calls==0


def test_actual_adapters_accept_context_and_preserve_single_question():
    """真实适配器分别渲染同一快照，System One 保持十三类单问题，重型用实际消息包装。"""
    from pathlib import Path
    from intent.decision_model_adapter import DecisionModelAdapter
    from intent.router_fallback_adapter import RouterFallbackAdapter
    from intent.template_loader import load_intent_template
    from tests.test_decision_model_adapter import FakeTypeSafeClient,FakeTypeSafeResult,FakeChoiceAnswer
    from tests.test_router_fallback_adapter import FakeChatResponse
    from tests.test_coreference_rules import snapshot,entity
    from tests.test_context_session import settings
    from conversation.session import ContextSession
    assert 'context' in inspect.signature(DecisionModelAdapter.classify).parameters,'CC-09 快模型尚未接入上下文'
    assert 'context' in inspect.signature(RouterFallbackAdapter.classify).parameters,'CC-09 重型尚未接入上下文'
    template=load_intent_template(Path(__file__).resolve().parents[1]/'config/intent_templates.yaml')
    config=settings(window_tokens=200000)
    config['budget']['profiles']['fast_classify']['model']='decision-model-preview'
    session=ContextSession(snapshot([entity()]),'run',config)
    client=FakeTypeSafeClient(FakeTypeSafeResult(FakeChoiceAnswer('store_info',.9,{'store_info':.9,'faq':.1})))
    DecisionModelAdapter(client,template).classify('这家几点开门',context=session)
    assert len(client.calls)==1 and set(client.calls[0]['questions'])=={'intent'}
    assert len(client.calls[0]['questions']['intent']['criteria'])==13 and 'store-a' in client.calls[0]['state']
    class Heavy:
        """记录实际重型模型消息与输出预留，不返回额外复合字段。"""
        _default_params={'model':'synthetic-test','temperature':.1,'stream':False}
        def invoke(self,messages,**kwargs):
            """模拟 SDK 接收已经计量的完整参数，不增加隐藏提示。"""
            self.messages=messages;self.params=kwargs
            return FakeChatResponse('{"intent":"store_info","confidence":0.9,"scores":{"store_info":0.9,"faq":0.1}}')
    heavy=Heavy();result=RouterFallbackAdapter(heavy,template).classify('这家几点开门',context=session)
    assert result.intent=='store_info' and 'store-a' in str(heavy.messages) and heavy.params['max_tokens']==200
    assert [row['snapshot_version'] for row in session.observations]==[5,5]


def test_real_systemone_sdk_wire_body_is_fully_budgeted():
    """真实SDK通过本地传输发送，核算最终HTTP正文而非替身方法参数；不发在线模型请求。"""
    import json
    import uuid
    import httpx2
    from typesafe_sdk import TypeSafeClient,RetryPolicy
    from pathlib import Path
    from intent.decision_model_adapter import DecisionModelAdapter
    from intent.template_loader import load_intent_template
    from conversation.session import ContextSession
    from conversation.budget import count_text,serialize_request
    from tests.test_context_session import settings
    from tests.test_coreference_rules import snapshot
    sent=[]
    def transport(request):
        """只捕获公开JSON正文；动态测试令牌不进入日志或断言输出。"""
        sent.append(json.loads(request.content))
        return httpx2.Response(200,json={'model':'decision-model-preview','usage':{'input_tokens':10,'output_tokens':0},
            'answers':{'intent':{'type':'choice','choice':'store_info','confidence':.9,'probabilities':{'store_info':.9,'faq':.1}}}})
    config=settings(window_tokens=200000);config['budget']['profiles']['fast_classify']['model']='decision-model-preview'
    session=ContextSession(snapshot([]),'run',config,current_source_id='current-source')
    template=load_intent_template(Path(__file__).resolve().parents[1]/'config/intent_templates.yaml')
    with TypeSafeClient(api_key=uuid.uuid4().hex,base_url='https://synthetic.invalid',
            transport=httpx2.MockTransport(transport),retry=RetryPolicy(max_retries=0)) as client:
        result=DecisionModelAdapter(client,template).classify('那家几点关门',context=session)
    assert result.intent=='store_info' and len(sent)==1 and set(sent[0])=={'state','model','questions'}
    assert set(sent[0]['questions'])=={'intent'} and len(sent[0]['questions']['intent']['criteria'])==13
    assert session.observations[-1]['measurement']['input_tokens']==count_text(serialize_request(sent[0]))+20
