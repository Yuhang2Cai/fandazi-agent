"""TL-07真实链路回归：任务受理原文须有同事务来源证明，不能借控制序号缺口放宽来源校验。"""
import hashlib
import copy
import pytest
from sqlalchemy import select
from tests.task_test_support import task_case


def test_claim_keeps_immutable_source_proof_in_receipt(task_case):
    """实际MySQL认领后检查持久回执，防止重启只能看到最新检查点而丢失此前输入来源。"""
    c=task_case
    with c['store'].engine.connect() as connection:
        row=connection.execute(select(c['store'].turns).where(
            c['store'].turns.c.turn_id==c['fence']['turnId'])).mappings().one()
    expected={**c['request'].context['conversationSource'],
        'bodySha256':hashlib.sha256(c['request'].query.encode('utf-8')).hexdigest()}
    assert row.get('source_evidence')==expected,'受理回执缺少不可变原文来源证明'


def sample():
    """模拟控制占序号1、业务从2开始；外任务故障不得污染已证实完整的本任务。"""
    from conversation.models import ConversationScope,ConversationEvent,ContextSnapshot
    scope=ConversationScope(user_id='synthetic',session_id='session',epoch='epoch')
    event=ConversationEvent(source_id='source-business',turn_seq=2,event_seq=0,run_id='run',
        trace_id='trace',kind='user',body={'text':'查询门店营业时间'})
    foreign=ConversationEvent(source_id='foreign',turn_seq=3,event_seq=0,run_id='foreign-run',
        trace_id='trace',kind='source_gap',body={'reason':'spring_history_not_recorded'})
    proof=dict(sourceMessageId=event.source_id,conversationEpoch=scope.epoch,turnSequence=2,historyRecorded=True,
        bodySha256=hashlib.sha256(event.body['text'].encode('utf-8')).hexdigest())
    return ContextSnapshot(scope=scope,version=2,source_gap=True,events=(event,foreign)),[dict(run_id='run',source_evidence=proof)]


def test_control_sequence_gap_is_resolved_only_with_complete_task_receipts():
    """真实问题的最小投影：完整持久清单证明业务第2轮存在，外任务故障与控制无需注入。"""
    from conversation.task_context import project_task_snapshot
    snapshot,receipts=sample()
    result=project_task_snapshot(snapshot,'run',{'run'},source_receipts=receipts)
    assert result.source_gap is False and len(result.events)==1
    # 未经受理清单证明的老入口继续保守拒绝，不能全局关闭AG02保护。
    assert project_task_snapshot(snapshot,'run',{'run'}).source_gap is True


@pytest.mark.parametrize('fault',['missing_proof','missing_user','wrong_body','wrong_epoch','wrong_sequence','history_failed','explicit_gap','extra_user','missing_receipt'])
def test_missing_or_changed_task_source_remains_blocked(fault):
    """缺回执、丢原文、错序号及历史未落库均保持缺口，防止为修通UI而默许不完整来源。"""
    from conversation.task_context import project_task_snapshot
    snapshot,receipts=sample();receipts=copy.deepcopy(receipts)
    proof=receipts[0]['source_evidence'];events=snapshot.events
    if fault=='missing_proof':receipts[0]['source_evidence']=None
    elif fault=='missing_user':events=events[1:]
    elif fault=='wrong_body':proof['bodySha256']='0'*64
    elif fault=='wrong_epoch':proof['conversationEpoch']='another-epoch'
    elif fault=='wrong_sequence':proof['turnSequence']=1
    elif fault=='history_failed':proof['historyRecorded']=False
    elif fault=='explicit_gap':events=(*events,events[1].model_copy(update={'run_id':'run'}))
    elif fault=='extra_user':events=(*events,events[0].model_copy(update={'source_id':'unclaimed-source'}))
    else:receipts=[]
    result=project_task_snapshot(snapshot.model_copy(update={'events':events}),'run',{'run'},source_receipts=receipts)
    assert result.source_gap is True


def test_store_reads_proven_scope_and_rejects_foreign_binding(task_case):
    """真实MySQL读取回执后投影；本任务完整可用，调用方追加外run不能扩大召回范围。"""
    from conversation.tasks import TaskConflict
    c=task_case;run=c['request'].run_id
    assert c['store'].task_context_snapshot(c['scope'],run,{run}).source_gap is False
    with pytest.raises(TaskConflict,match='绑定不完整'):
        c['store'].task_context_snapshot(c['scope'],run,{run,'foreign-run'})


def test_real_claim_after_control_sequence_gap_has_usable_task_context(task_case):
    """复现首业务输入序号2：原账本标缺口，同事务受理证明使2.2可用，2.1规则仍保留。"""
    import uuid
    from service.models import RunRequest
    from conversation.models import ConversationScope
    c=task_case;raw=c['request'].model_dump(by_alias=True);tag=str(uuid.uuid4())
    raw['sessionId']='source-regression-'+tag;raw['runId']='run-'+tag;raw['traceId']=str(uuid.uuid4())
    raw['context']['conversationSource'].update(sourceMessageId='source-'+tag,turnSequence=2)
    fence=raw['context']['taskAdmission']['fence'];fence.update(runId=raw['runId'],turnId='turn-'+tag,conversationTaskId='task-'+tag)
    fence['scope']['sessionId']=raw['sessionId'];raw['context']['taskAdmission']['sourceMessageId']='source-'+tag
    request=RunRequest.model_validate(raw);scope=ConversationScope(user_id=request.user_id,session_id=request.session_id,epoch='epoch-a')
    authoritative=dict(traceId=request.trace_id,bodySha256=hashlib.sha256(request.query.encode()).hexdigest(),
        source=request.context['conversationSource'],admission=request.context['taskAdmission'],completedResult=None)
    accepted=c['store'].claim(request,authoritative)
    assert accepted['disposition']=='claimed'
    assert c['ledger'].load_snapshot(scope).source_gap is True
    assert c['store'].task_context_snapshot(scope,request.run_id,{request.run_id}).source_gap is False
    # 指代澄清与确认前另有只读快照入口，也必须使用同一来源核验，而非重新引入全会话缺口。
    import asyncio
    from contextvars import ContextVar
    from types import SimpleNamespace
    from service.engine import RunEngine
    engine=RunEngine.__new__(RunEngine);engine.conversation_store=c['ledger']
    current=ContextVar('synthetic-source-regression',default=dict(fence=fence,owner=accepted['owner']))
    engine.task_runtime=SimpleNamespace(store=c['store'],current=current)
    assert asyncio.run(engine._context_snapshot(request)).source_gap is False,'指代读取仍误用全会话序号缺口'
