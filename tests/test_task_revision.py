"""TL-06修订边界：归属只解释一次，非法限制不撤销准备，真实本地检查点先于内部撤销HTTP。"""
import asyncio
import copy
import hashlib
import pytest
from types import SimpleNamespace
from service.engine import RunEngine
from conversation.models import ContextSnapshot,ConversationScope
from tests.task_test_support import task_case


def interpret_case(result):
    """建立纯组件解释环境；不声称模型、领域工具或Spring在线测量。"""
    class Extractor:
        async def interpret(self,*args):return copy.deepcopy(result)
    engine=RunEngine(None,Extractor(),None,None);pauses=[]
    async def pause(state,request,emit,snapshot,candidates,question,kind='reference'):pauses.append(kind)
    async def record(*args):return None
    engine._context_pause=pause;engine._record_context=record
    snapshot=ContextSnapshot(scope=ConversationScope(user_id='synthetic-user',session_id='synthetic-session',epoch='synthetic-epoch'))
    session=SimpleNamespace(snapshot=snapshot,current_source_id='synthetic-source',resolution=None,facts=lambda intent:{'constraints':[]})
    state=dict(intent='group_buy_order',contextPurpose='purchase',contextProtocolVersion='2.2',phase='confirmation',status='waiting_confirmation',
        slots={'quantity':1},prepared={'confirmationGrantId':'synthetic-private'},summary={'title':'原摘要'},actionVersion=1,
        taskInputDecision={'action':'revise','reasonCode':'semantic_revision'})
    request=SimpleNamespace(schema_version='2.2',query='数量改为2份',context={})
    return engine,state,request,session,pauses


def result(**changes):
    """指定金标解释，不从被测函数生成期望值。"""
    return dict(status='ready',purpose='purchase',purpose_evidence='数量',turn_role='correction',slots={'quantity':2},objects=[],
        unsupported_conditions=[],candidates=[],**changes)


def test_invalid_revision_keeps_original_preparation_and_action_version():
    """非法原文区间只能澄清，不能先清私有准备或推进动作版本导致旧确认被错误撤销。"""
    value=result();value['candidates']=[dict(field='quantity',value=2,raw='数量改为2份',start=1,end=7,operation='set',scope='current_run',confidence=1.)]
    engine,state,request,session,pauses=interpret_case(value)
    assert not asyncio.run(engine._interpret_context(state,request,None,session))
    assert state['prepared']=={'confirmationGrantId':'synthetic-private'} and state['actionVersion']==1
    assert state['slots']['quantity']==1 and 'taskPreparationInvalidation' not in state and pauses==['purpose']


def test_validated_ownership_cannot_be_reclassified_as_legacy_task_switch():
    """2.2前置已接纳同任务修订后，抽槽模型的turn_role不能重新走旧任务切换询问。"""
    value=result();value['turn_role']='new_task';engine,state,request,session,pauses=interpret_case(value)
    assert asyncio.run(engine._interpret_context(state,request,None,session))
    assert not pauses and state['slots']['quantity']==2 and state['actionVersion']==2


def test_task_reference_ambiguity_still_stops_before_business():
    """2.2必须沿AG02消歧门禁，不能因协议升级跳过两个候选的澄清。"""
    engine,state,request,session,pauses=interpret_case(result());state.update(phase='initial',slots={})
    request.query='买这个';request.context={'conversationSource':{'sourceMessageId':'synthetic-source'}}
    async def snapshot(*args):return session.snapshot
    engine._context_snapshot=snapshot
    engine.context_resolver=lambda *args,**kwargs:dict(status='ambiguous',bindings=[],candidates=[],clarification='请选择一个套餐')
    assert asyncio.run(engine._handle_context_reference(state,request,None,session=session))
    assert pauses==['reference']


def test_self_owned_order_collection_does_not_bind_previous_deal_candidate():
    """“我的订单”是本人集合查询，候选模型不能把它改成上一轮套餐的对象澄清。

    该测试复现 AG05 Android 链路：受理模型返回了候选缺失，但任务确定性解析确认原文
    没有具体回指。此时必须继续订单列表读取，不能暂停并要求用户选择旧套餐。
    """

    from conversation.task_context import resolve_task_context
    from tests.test_coreference_rules import entity,snapshot

    engine,state,request,session,pauses=interpret_case(result())
    state.update(phase='initial',status='running',slots={'operation':'query'},prepared={})
    request.query='先查下我的订单'
    request.context={'conversationSource':{'sourceMessageId':'synthetic-source'}}
    session.snapshot=snapshot([entity(kind='deal',identifier='deal-a')])
    session.resolution=dict(status='missing',bindings=[],candidates=[],clarification='请明确引用的对象。',
        reasonCode='validated_candidate_model',model_calls=1)
    engine.context_resolver=resolve_task_context

    async def current_snapshot(*_args):
        """返回包含上一轮套餐的可信公开快照。"""
        return session.snapshot

    engine._context_snapshot=current_snapshot
    assert not asyncio.run(engine._handle_context_reference(state,request,None,session=session))
    assert pauses==[] and state.get('contextClarification') is None


def test_pending_revision_is_persisted_and_settled_before_fresh_action(task_case):
    """真实Agent MySQL：撤销HTTP前可读待撤销标记；成功去重后才分配新准备动作键。"""
    from conversation.task_control import TaskRuntime
    c=task_case;observed=[]
    class Authority:
        async def admission(self,request):return c['authoritative']
        async def invalidate_preparation(self,request,version,fields):
            saved=c['runs'].load(request.run_id);observed.append(copy.deepcopy(saved['taskPreparationInvalidation']))
            assert saved['prepared']=={} and version==2 and fields==['quantity']
            return dict(schemaVersion='2.2',state='invalidated',actionVersion=2)
    runtime=TaskRuntime(c['store'],Authority(),enabled=True)
    async def exercise():
        token=runtime.current.set(dict(request=c['request'],fence=c['fence'],owner=c['owner'],save_lock=asyncio.Lock(),action_lock=asyncio.Lock()))
        try:
            state=copy.deepcopy(c['state']);state.update(prepared={},actionVersion=2,
                taskPreparationInvalidation=dict(actionVersion=2,changedFields=['quantity'],status='pending'))
            await runtime.action_version(state,'new-quote','create_purchase_quote',{'quantity':2})
            assert len(observed)==1,'待撤销记录未结算时不能进入新的准备动作'
            assert c['runs'].load(c['request'].run_id)['taskPreparationInvalidation']['status']=='completed'
            await runtime.action_version(state,'new-quote','create_purchase_quote',{'quantity':2});assert len(observed)==1
        finally:runtime.current.reset(token)
    asyncio.run(exercise())


def test_strict_quantity_answer_uses_trusted_wait_and_original_digits():
    """数量字段等待中的整句整数无需模型猜测单位；既不能改写原句，也不能接受复合指令。"""
    engine,state,request,session,pauses=interpret_case(result());state.update(phase='quantity',status='waiting_input',prepared={},slots={})
    state['taskInputDecision']={'action':'continue','reasonCode':'strict_quantity'};request.query='2'
    class UnusedExtractor:
        async def interpret(self,*args):raise AssertionError('确定数量答案不得重新请求类内模型')
    engine.extractor=UnusedExtractor()
    assert asyncio.run(engine._interpret_context(state,request,None,session))
    assert state['slots']['quantity']==2 and not pauses


def test_validated_parameterless_coupon_query_does_not_repeat_context_model():
    """新优惠券查询的意图和目的已由受理回执验证时，不应再次调用模型并随机退回目的澄清。"""
    engine,state,request,session,pauses=interpret_case(result())
    request.query='查询我账户里快过期的优惠券'
    state.update(intent='coupon',contextPurpose=None,phase='initial',status='running',slots={},prepared={})
    state['taskInputDecision']={
        'action':'insert','targetTaskId':None,'newRequest':request.query,'intent':'coupon','purpose':'query',
        'executionQuerySha256':hashlib.sha256(request.query.encode()).hexdigest(),
    }
    class ForbiddenExtractor:
        """受理阶段已经完成相同原文的类内解释，重复调用即代表缺陷仍存在。"""
        async def interpret(self,*args):
            """若生产代码再次请求模型则使测试失败。"""
            raise AssertionError('无参数优惠券查询不得重复调用类内模型')
    engine.extractor=ForbiddenExtractor()

    assert asyncio.run(engine._interpret_context(state,request,None,session))
    assert state['contextPurpose']=='query' and state['slots']=={} and state['contextObjects']==[]
    assert not pauses


@pytest.mark.parametrize('query,expected',[
    ('购买数量改成2份',2),('购买数量改为3份',3),('数量修改成4份',4),
    ('购买数量改成2份，另买套餐',None),('购买数量改成2人',None),('购买数量改成0份',None)])
def test_complete_purchase_quantity_revision_preserves_original_object(query,expected):
    """明确完整数量字段修订不依赖模型重猜原套餐；附加业务、人数或非法数量仍交原门控。"""
    engine,state,request,session,pauses=interpret_case(result())
    session.facts=lambda intent:{'constraints':[dict(field='quantity',status='active',scope='current_run',
        goal_ref=None,value=1,fact_id='old-quantity')]}
    actual=RunEngine._explicit_quantity_correction(state,query,session,allow_short_revision=True)
    if expected is None:assert actual is None
    else:
        assert actual is not None,'完整购买数量修订不能要求重新选择已知套餐'
        assert actual['slots']=={'quantity':expected} and actual['objects']==[]
        assert actual['candidates'][0]['supersedes']=='old-quantity'


def test_quantity_fact_replays_only_with_same_run_quantity_wait():
    """公开原文裸数字仅在同run此前明确等待数量时成为有效事实；不能借其他run/字段填数量。"""
    from conversation.models import ConversationEvent
    from conversation.projection import project_facts
    scope=ConversationScope(user_id='synthetic-user',session_id='synthetic-session',epoch='synthetic-epoch')
    def event(source,turn,seq,kind,body,run='same-run'):
        return ConversationEvent(source_id=source,turn_seq=turn,event_seq=seq,run_id=run,trace_id='synthetic-trace',kind=kind,body=body)
    candidate=dict(field='quantity',value=2,raw='2',start=0,end=1,operation='set',scope='current_run',confidence=1.,goal_ref=None,supersedes=None)
    user=event('quantity-source',2,0,'user',{'text':'2'})
    fact=event('quantity-source',2,1,'constraint',dict(candidate=candidate,typedField='quantity'))
    for phase,run,expected in [('quantity','same-run','active'),('reason','same-run','unresolved'),('quantity','other-run','unresolved')]:
        pending=event('wait-source',1,0,'pending',dict(run_id=run,intent='group_buy_order',status='waiting_input',phase='waiting_input',business_phase=phase),run)
        view=project_facts(ContextSnapshot(scope=scope,events=(pending,user,fact)))
        assert view.constraints[0]['status']==expected


@pytest.mark.parametrize('quantity',[2,99,100])
@pytest.mark.parametrize('restored',[False,True])
def test_short_explicit_quantity_revision_preserves_known_deal_without_model(quantity,restored):
    """2.2完整改成N份只替换真实数量事实；已知套餐保留，不能让模型复制历史ID而阻塞。"""
    from conversation.facts import validate_candidate
    engine,state,request,session,pauses=interpret_case(result())
    # 测试固定原句按实际码点构造数量事实，先确认前置有效，避免把错误夹具当产品红测。
    text='购买套餐fixture-deal，数量1份';start=text.index('数量')
    old=validate_candidate(text,dict(field='quantity',value=1,raw=text[start:],start=start,end=len(text),
        operation='set',scope='current_run',confidence=1.),'old-source:0',())
    assert old['status']=='active'
    session.facts=lambda intent:{'constraints':[old]}
    state['slots'].update(dealId='fixture-deal',operation='purchase');request.query=f'改成{quantity}份'
    if restored:
        # 用真实恢复转换器清旧准备并推进代次；明确新输入仍须保留数量事实及原套餐。
        from conversation.task_control import refresh_checkpoint
        state=refresh_checkpoint(state,2)
    class UnusedExtractor:
        """此组件禁止重猜已知购买对象；真实在线归属仍由前置接口核验。"""
        async def interpret(self,*args):raise AssertionError('明确同任务改成N份不得重新抽取历史套餐ID')
    engine.extractor=UnusedExtractor()
    assert asyncio.run(engine._interpret_context(state,request,None,session))
    assert not pauses and state['slots']=={'dealId':'fixture-deal','quantity':quantity,'operation':'purchase'}
    # 恢复已由控制撤销旧授权并推进到版本2；普通修订才登记新的参数撤销，不重复撤销恢复后的准备。
    assert 'prepared' not in state and state['actionVersion']==2
    if restored:
        assert 'taskPreparationInvalidation' not in state and state['phase']=='initial'
    else:
        assert state['taskPreparationInvalidation']==dict(actionVersion=2,changedFields=['quantity'],status='pending')


@pytest.mark.parametrize('text,enabled,changes,count',[
    ('改成2份',False,{},1),('改成0份',True,{},1),('改成101份',True,{},1),
    ('改成2人',True,{},1),('改成2',True,{},1),('改成2.5份',True,{},1),
    ('不要改成2份',True,{},1),('改成2份，顺便支付',True,{},1),
    ('改成2份',True,{'phase':'initial'},1),('改成2份',True,{'contextPurpose':'pay'},1),
    ('改成2份',True,{'intent':'refund_after_sale'},1),('改成2份',True,{},0),
    ('改成2份',True,{},2),('改成2份',True,{'slots':{'quantity':3}},1)])
def test_short_revision_cannot_bypass_old_protocol_or_purchase_evidence(text,enabled,changes,count):
    """旧协议、复合目标、非法份数或非唯一数量事实都不得借简短修订获得准备权限。"""
    state=dict(intent='group_buy_order',contextPurpose='purchase',phase='confirmation',slots={'quantity':1})
    state.update(changes)
    rows=[dict(field='quantity',status='active',scope='current_run',goal_ref=None,value=1,fact_id='fact-'+str(i)) for i in range(count)]
    session=SimpleNamespace(facts=lambda intent:{'constraints':rows})
    assert RunEngine._explicit_quantity_correction(state,text,session,allow_short_revision=enabled) is None


@pytest.mark.parametrize('changes',[
    {'freshActionGeneration':3},{'executionGeneration':1,'freshActionGeneration':1},
    {'prepared':{'confirmationGrantId':'synthetic-old'}},{'uncertain':True},
    {'inFlightWrite':{'tool':'create_group_buy_order'}},{'plan':{'tasks':[]}},
    {'paymentResumeOrderId':'synthetic-order'},{'completedActionReceipt':{'tool':'create_group_buy_order'}}])
def test_restored_short_revision_requires_clean_same_generation_checkpoint(changes):
    """恢复标记不能跳过代次/旧授权/写入待核查检查，也不能把已建订单或复合图重新购买。"""
    state=dict(intent='group_buy_order',contextPurpose='purchase',phase='initial',status='waiting_confirmation',
        slots={'quantity':1},executionGeneration=2,freshActionGeneration=2)
    state.update(changes)
    session=SimpleNamespace(facts=lambda intent:{'constraints':[dict(field='quantity',status='active',scope='current_run',goal_ref=None,value=1,fact_id='old')]})
    assert RunEngine._explicit_quantity_correction(state,'改成2份',session,allow_short_revision=True) is None
