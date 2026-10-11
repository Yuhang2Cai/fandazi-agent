"""TL-05检查点与迟到响应：真实MySQL代次CAS和跨请求唯一认领，不以进程锁代替。"""
import copy
import pytest
from conversation.tasks import TaskFenced,TaskConflict
from tests.task_test_support import task_case


def test_late_model_response_cannot_overwrite_paused_slots(task_case):
    """S11：模型返回前发生暂停，旧响应保存失败，原槽位和已完成节点仍在。"""
    c=task_case;c['store'].apply_once(c['command']);late={**c['state'],'slots':{'reason':'迟到模型改写'}}
    with pytest.raises(TaskFenced):c['store'].save_checkpoint(c['fence'],c['owner'],late)
    assert c['runs'].load(c['request'].run_id)['slots']==c['state']['slots']


def test_same_turn_duplicate_does_not_receive_another_owner(task_case):
    """S25：持久认领跨实例回读processing；即使租约到期也不能自动重跑。"""
    from sqlalchemy import update
    from datetime import datetime
    c=task_case
    with c['store'].engine.begin() as db:db.execute(update(c['store'].turns).where(c['store'].turns.c.turn_id==c['fence']['turnId']).values(lease_until=datetime(2000,1,1)))
    result=c['store'].claim(c['request'],c['authoritative']);assert result==dict(disposition='processing',owner=None,completion=None)


def test_forged_raw_query_does_not_claim_valid_admission(task_case):
    """内部JWT和真实turn不能用于另一原文；必须核对Spring持久正文摘要。"""
    c=task_case;request=c['request'].model_copy(update={'query':'伪造新目标'})
    with pytest.raises(TaskConflict,match='原文或来源'):c['store'].claim(request,c['authoritative'])


def test_new_followup_run_does_not_copy_terminal_private_state(task_case):
    """S21：已结束run不重开；同task合法新run有独立检查点，不复制prepared或pending。"""
    c=task_case;terminal={**c['state'],'status':'succeeded','prepared':{'confirmationGrantId':'synthetic-private'}}
    c['store'].save_checkpoint(c['fence'],c['owner'],terminal)
    raw=c['request'].model_dump(by_alias=True);raw['context']['taskAdmission']['fence']['turnId']='new-turn'
    raw['context']['taskAdmission']['fence']['taskVersion']=3
    authority=copy.deepcopy(c['authoritative']);authority['admission']=raw['context']['taskAdmission']
    with pytest.raises(TaskConflict,match='终态'):c['store'].claim(type(c['request']).model_validate(raw),authority)


def test_stale_checkpoint_version_cannot_overwrite_newer_slots(task_case):
    """同turn共享owner也必须CAS，避免两个已完成读取的旧快照覆盖较新纠正/节点。"""
    c=task_case;new={**c['state'],'slots':{'reason':'最新原因'}}
    c['store'].save_checkpoint(c['fence'],c['owner'],new)
    with pytest.raises(TaskConflict,match='检查点版本'):c['store'].save_checkpoint(c['fence'],c['owner'],c['state'])
    assert c['runs'].load(c['request'].run_id)['slots']=={'reason':'最新原因'}


def completion(c):
    """人工固定完整完成结果；不从被测仓储返回值推导预期task/run身份。"""
    from service.streaming import make_event
    from service.contracts import Contracts
    event=make_event(c['request'],Contracts(),0,'run_completed',{'message':'合成推荐完成'},'succeeded')
    return dict(schemaVersion='2.2',turnId=c['fence']['turnId'],fence=c['fence'],sourceMessageId=c['request'].context['taskAdmission']['sourceMessageId'],
        result=dict(schemaVersion='2.2',runId=c['request'].run_id,traceId=c['request'].trace_id,status='succeeded',intent='deal_recommendation',events=[event]))


def test_local_completion_same_result_is_idempotent_and_changed_result_rejected(task_case):
    """完成存储重复不能要求业务重跑，同turn异结果须冲突。"""
    c=task_case;raw=completion(c);c['store'].complete(c['fence'],c['owner'],raw)
    try:c['store'].complete(c['fence'],c['owner'],raw)
    except TaskConflict:pytest.fail('同轮次同完成结果必须幂等回读')
    changed=copy.deepcopy(raw);changed['result']['events'][0]['payload']['message']='改了答复'
    with pytest.raises(TaskConflict):c['store'].complete(c['fence'],c['owner'],changed)


def test_new_followup_run_has_no_old_grant_or_pending_and_restart_keeps_binding(task_case):
    """S04/S21：仓储重新装配后保留历史归属，新run独立，不把终态prepared/pending带过去。"""
    from conversation.task_store import TaskStore
    from conversation.store import ConversationStore
    from service.state import MySqlRunStore
    c=task_case;c['store'].save_checkpoint(c['fence'],c['owner'],{**c['state'],'status':'succeeded','prepared':{'confirmationGrantId':'synthetic-private'},'pending':['旧未完成事项']})
    c['store'].complete(c['fence'],c['owner'],completion(c))
    rebuilt=TaskStore(MySqlRunStore(c['store'].engine),ConversationStore(c['store'].engine))
    raw=c['request'].model_dump(by_alias=True);raw.update(runId='followup-'+c['request'].run_id,traceId='followup-trace')
    raw['context']['conversationSource'].update(sourceMessageId='followup-source',turnSequence=2)
    admission=raw['context']['taskAdmission'];admission.update(sourceMessageId='followup-source');admission['fence'].update(runId=raw['runId'],turnId='followup-'+c['fence']['turnId'],taskVersion=4,executionGeneration=2)
    authority=copy.deepcopy(c['authoritative']);authority.update(traceId=raw['traceId'],source=raw['context']['conversationSource'],admission=admission)
    assert rebuilt.claim(type(c['request']).model_validate(raw),authority)['disposition']=='claimed'
    current=c['runs'].load(raw['runId']);assert 'prepared' not in current and 'pending' not in current and current['slots']=={}
    assert c['runs'].load(c['request'].run_id)['status']=='succeeded'


def test_concurrent_first_claim_has_one_owner_across_store_instances(task_case):
    """S25：两个线程/数据库事务争同新turn，必须一claimed一processing，不靠RunEngine asyncio锁。"""
    from concurrent.futures import ThreadPoolExecutor
    from conversation.task_store import TaskStore
    c=task_case;raw=c['request'].model_dump(by_alias=True);raw.update(runId='claim-'+c['request'].run_id,sessionId='claim-'+c['request'].session_id)
    a=raw['context']['taskAdmission'];a['fence'].update(conversationTaskId='claim-'+c['fence']['conversationTaskId'],runId=raw['runId'],turnId='claim-'+c['fence']['turnId']);a['fence']['scope']['sessionId']=raw['sessionId']
    authority=copy.deepcopy(c['authoritative']);authority['admission']=a
    request=type(c['request']).model_validate(raw);other=TaskStore(c['runs'],c['ledger'])
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(store.claim,request,authority) for store in (c['store'],other)]
        rows=[f.result(timeout=10) for f in futures]
    assert sorted(row['disposition'] for row in rows)==['claimed','processing'] and sum(row['owner'] is not None for row in rows)==1
