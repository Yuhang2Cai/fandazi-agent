"""TL-06修订边界：归属只解释一次，非法限制不撤销准备，真实本地检查点先于内部撤销HTTP。"""
import asyncio
import copy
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
