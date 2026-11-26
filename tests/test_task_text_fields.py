"""TL09已受理自由文本字段：同任务真实停点与本轮原文匹配才本地填入，不重新分类或授信对象。"""
import asyncio,hashlib
from types import SimpleNamespace
import pytest
from conversation.models import ConversationEvent
from conversation.session import ContextSession
from service.engine import RunEngine
from tests.test_coreference_rules import snapshot
from tests.test_context_session import settings


def field_case(field='reason'):
    """建立同run可追溯pending及当前user事件；只有模型传输是禁止调用的替身。"""
    intent='refund_after_sale' if field=='reason' else 'complaint'
    purpose='prepare_refund' if field=='reason' else 'prepare_complaint'
    query={'reason':'因为临时生病不能到店，需要退还费用','subject':'投诉主题是商家服务态度恶劣','description':'商家没有提前通知取消预约'}[field]
    pending=dict(run_id='run',intent=intent,status='waiting_input',business_phase=field,
        objects={'voucherId':'original-voucher'} if field=='reason' else {},object_provenance='unverified_slots',source_refs=['old:1'])
    events=(ConversationEvent(source_id='old',turn_seq=1,event_seq=1,run_id='run',trace_id='old-trace',kind='pending',body=pending),
        ConversationEvent(source_id='new',turn_seq=2,event_seq=0,run_id='run',trace_id='new-trace',kind='user',body={'text':query}))
    session=ContextSession(snapshot([],pending=(pending,),events=events),'run',settings(window_tokens=200000),current_source_id='new',task_run_ids={'run'})
    state=dict(runId='run',userId=session.snapshot.scope.user_id,sessionId=session.snapshot.scope.session_id,conversationTaskId='task',intent=intent,contextPurpose=purpose,phase=field,status='waiting_input',slots={},
        taskInputDecision=dict(action='continue',targetTaskId='task',newRequest=None,reasonCode='field_input',
            executionQuerySha256=hashlib.sha256(query.encode()).hexdigest()))
    request=SimpleNamespace(schema_version='2.2',query=query,context={})
    return state,request,session


@pytest.mark.parametrize('field',['reason','subject','description'])
def test_trusted_first_text_field_keeps_entire_original_without_model(field):
    """归属及真实停点已核验后直接保存完整原文，不能被模型重复候选的错误下标阻塞。"""
    state,request,session=field_case(field)
    class ForbiddenExtractor:
        """本场景不应再让模型解释已知自由文本字段；其他情况沿原解释器。"""
        async def interpret(self,*args):
            """若调用旧模型路径立即失败，证明确定字段未被再次抽取。"""
            raise AssertionError('已受理自由文本字段不应重复模型抽取')
    engine=RunEngine(None,ForbiddenExtractor(),None,None);recorded=[]
    async def record(*args):
        """仅收集生产函数真实生成的事实事件，不构造已通过的字段结果。"""
        recorded.append(args)
    engine._record_context=record
    async def forbidden_pause(*args):
        """合法完整字段若被误当否定限制则失败，防止内容被错误澄清吞掉。"""
        raise AssertionError('已受理字段内容中的取消预约不是撤销限制')
    engine._context_pause=forbidden_pause
    assert asyncio.run(engine._interpret_context(state,request,None,session))
    assert state['slots'][field]==request.query and state['contextPurpose'] in {'prepare_refund','prepare_complaint'}
    facts=[x for x in state['contextConstraints'] if x.get('field')==field]
    assert len(facts)==1 and facts[0]['status']=='active' and facts[0]['source_refs']==['new:0']
    assert state['contextObjects']==[],'字段原文不产生新的对象核验或交易确认'


@pytest.mark.parametrize('change',['foreign_target','wrong_hash','insert','new_request','old_protocol','filled','source_gap','missing_pending','display_stop'])
def test_untrusted_or_changed_field_never_bypasses_original_interpretation(change):
    """错任务/错原文/新目标/已有字段修订及不完整来源必须交原模型，不能本地吞成原因或正文。"""
    state,request,session=field_case()
    if change=='foreign_target':state['taskInputDecision']['targetTaskId']='other'
    elif change=='wrong_hash':state['taskInputDecision']['executionQuerySha256']='0'*64
    elif change=='insert':state['taskInputDecision']['action']='insert'
    elif change=='new_request':state['taskInputDecision']['newRequest']='查订单'
    elif change=='old_protocol':request.schema_version='2.1'
    elif change=='filled':state['slots']['reason']='原原因'
    elif change=='source_gap':session.snapshot=session.snapshot.model_copy(update={'source_gap':True})
    elif change=='display_stop':state['taskInputDecision']['reasonCode']='show_current_stop'
    else:session.snapshot=session.snapshot.model_copy(update={'pending':()})
    assert hasattr(RunEngine,'_trusted_task_text_answer'),'缺少可核验字段入口'
    assert RunEngine._trusted_task_text_answer(state,request,session) is None


@pytest.mark.parametrize('typed',['description',None,'reason'])
def test_typed_free_text_does_not_treat_quoted_cancel_as_constraint_removal(typed):
    """仅调用方已核验的完整同名文本字段允许包含取消叙述；普通或错类型候选仍保持否定歧义。"""
    from conversation.facts import validate_candidate
    query='商家没有提前通知取消预约'
    candidate=dict(field='description',value=query,raw=query,start=0,end=len(query),operation='set',scope='current_run',confidence=1.)
    fact=validate_candidate(query,candidate,'new:0',[],typed_field=typed)
    assert fact['status']==('active' if typed=='description' else 'unresolved')


@pytest.mark.parametrize('real_wait',[True,False])
def test_text_field_replay_rechecks_original_wait_instead_of_saved_validation(real_wait):
    """重放只承认同run真实文本停点；伪造validation或只写typedField不能绕过事实门禁。"""
    from conversation.projection import project_facts
    state,request,session=field_case('description');query=request.query
    events=tuple(x for x in session.snapshot.events if real_wait or x.kind!='pending')
    event=ConversationEvent(source_id='new',turn_seq=2,event_seq=1,run_id='run',trace_id='new-trace',kind='constraint',
        body=dict(typedField='description',candidate=dict(field='description',value=query,raw=query,start=0,end=len(query),
            operation='set',scope='current_run',confidence=1.),validation={'status':'active'}))
    projected=project_facts(session.snapshot.model_copy(update={'events':events+(event,)}))
    assert projected.constraints[0]['status']==('active' if real_wait else 'unresolved')
