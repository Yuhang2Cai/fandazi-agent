"""未知写核查回归：真实MySQL、原task/run/turn/执行键及只读权威证据，不伪造业务提交。

本文件的receipt是明确组件输入，不能冒称真实Spring回执；真实订单与HTTP核查另由
test_task_control_live_faults覆盖。重点防止未知/错归属/错键/旧检查点解除执行栅栏。
"""
import copy
import pytest
from conversation.tasks import TaskConflict,digest
from tests.task_test_support import task_case


def uncertain_case(c):
    """建立合成未知写检查点，保留已完成旧节点；不直接在业务表插入订单或退款。"""
    state=copy.deepcopy(c['state']);node='refund-write';tool='request_refund'
    state.update(inFlightWrite=node,uncertain=True,taskActions={node:dict(tool=tool,version=1,generation=1,
        fingerprint=digest([tool,{'voucherId':'synthetic-voucher'}]),outcome='uncertain')})
    c['store'].save_checkpoint(c['fence'],c['owner'],state)
    assert c['store'].apply_once(c['command'])['status']=='uncertain'
    return node,tool


def receipt(c,candidate):
    """固定同原执行身份的组件证据；摘要没有grant、价格或完整请求正文。"""
    return dict(schemaVersion='2.2',state='committed',executionKeyHash=digest(candidate['executionKey']),
        conversationTaskId=c['fence']['conversationTaskId'],runId=c['request'].run_id,turnId=c['fence']['turnId'],
        toolName='request_refund',resources={'refundId':'verified-synthetic-refund'},summary={'status':'PENDING'})


def test_only_verified_original_receipt_can_release_uncertain_control(task_case):
    """同原键已提交证据保存完成节点，随后刷新原ACK；保留旧节点且不重放任何写。"""
    c=task_case;uncertain_case(c)
    candidates=c['store'].control_reconciliation_candidates(c['scope'],c['command']['commandId'])
    assert len(candidates)==1
    candidate=candidates[0]
    assert c['store'].settle_control_write(c['scope'],c['command']['commandId'],candidate,receipt(c,candidate))
    result=c['store'].refresh_control_ack(c['scope'],c['command']['commandId'])
    assert result['status']=='checkpoint_saved'
    state=c['runs'].load(c['request'].run_id)
    assert not state.get('inFlightWrite') and not state.get('uncertain')
    assert state['completedTasks']['refund-write']=={'refundId':'verified-synthetic-refund','status':'PENDING'}
    assert state['completedTasks']['first-write']==c['state']['completedTasks']['first-write']
    assert c['store'].apply_once(c['command'])==result


@pytest.mark.parametrize('bad',['unknown','task','run','turn','key','tool','resource'])
def test_unverified_receipt_cannot_change_checkpoint_or_ack(task_case,bad):
    """查不到或错身份/错工具/缺资源不能推断未执行，私有检查点与不明ACK逐字保持。"""
    c=task_case;uncertain_case(c);candidate=c['store'].control_reconciliation_candidates(c['scope'],c['command']['commandId'])[0]
    proof=receipt(c,candidate)
    if bad=='unknown':proof.update(state='unknown');proof.pop('toolName')
    elif bad=='resource':proof['resources']={}
    else:proof[{'task':'conversationTaskId','run':'runId','turn':'turnId','key':'executionKeyHash','tool':'toolName'}[bad]]='foreign'
    before=c['runs'].load(c['request'].run_id);ack=c['store'].lookup(c['scope'],c['command']['commandId'])
    assert not c['store'].settle_control_write(c['scope'],c['command']['commandId'],candidate,proof)
    assert c['store'].refresh_control_ack(c['scope'],c['command']['commandId'])==ack
    assert c['runs'].load(c['request'].run_id)==before and c['store'].lookup(c['scope'],c['command']['commandId'])==ack


def test_stale_receipt_cannot_overwrite_concurrent_checkpoint(task_case):
    """网络核查期间检查点变化时必须CAS拒绝，不用旧receipt覆盖较新私有状态。"""
    from sqlalchemy import update
    c=task_case;uncertain_case(c);candidate=c['store'].control_reconciliation_candidates(c['scope'],c['command']['commandId'])[0]
    with c['store'].engine.begin() as db:
        db.execute(update(c['store'].tasks).where(c['store'].tasks.c.task_id==c['fence']['conversationTaskId']).values(checkpoint_version=candidate['checkpointVersion']+1))
    with pytest.raises(TaskConflict,match='检查点'):
        c['store'].settle_control_write(c['scope'],c['command']['commandId'],candidate,receipt(c,candidate))


def test_restart_between_settlement_and_ack_refresh_keeps_completed_node(task_case):
    """核实节点已保存而ACK尚未刷新时重装仓储，只读原事实即可结束交接，不要求再次业务写入。"""
    from conversation.task_store import TaskStore
    c=task_case;uncertain_case(c);candidate=c['store'].control_reconciliation_candidates(c['scope'],c['command']['commandId'])[0]
    assert c['store'].settle_control_write(c['scope'],c['command']['commandId'],candidate,receipt(c,candidate))
    rebuilt=TaskStore(c['runs'],c['ledger'])
    assert rebuilt.control_reconciliation_candidates(c['scope'],c['command']['commandId'])==[]
    assert rebuilt.refresh_control_ack(c['scope'],c['command']['commandId'])['status']=='checkpoint_saved'
    assert c['runs'].load(c['request'].run_id)['completedTasks']['refund-write']['refundId']=='verified-synthetic-refund'


def test_verified_abort_remains_tombstone_when_old_apply_arrives(task_case):
    """未知写核实后才允许原退出墓碑完成；迟到旧apply不能把aborted改回checkpoint_saved。"""
    c=task_case;uncertain_case(c);aborting={**c['command'],'decision':'abort'}
    assert c['store'].apply_once(aborting)['status']=='uncertain'
    candidate=c['store'].control_reconciliation_candidates(c['scope'],c['command']['commandId'])[0]
    assert c['store'].settle_control_write(c['scope'],c['command']['commandId'],candidate,receipt(c,candidate))
    final=c['store'].refresh_control_ack(c['scope'],c['command']['commandId']);assert final['status']=='aborted'
    assert c['store'].apply_once(c['command'])==final


def test_concurrent_receipt_cas_has_one_settlement(task_case):
    """两个核查者拿同一旧检查点时仅一次保存成功，另一CAS拒绝，不能覆盖完成节点或推进两次版本。"""
    from concurrent.futures import ThreadPoolExecutor
    c=task_case;uncertain_case(c);candidate=c['store'].control_reconciliation_candidates(c['scope'],c['command']['commandId'])[0]
    proof=receipt(c,candidate)
    def settle():
        """只将预期CAS冲突记为观察；连接/SQL错误仍抛出使测试失败。"""
        try:return c['store'].settle_control_write(c['scope'],c['command']['commandId'],candidate,proof)
        except TaskConflict:return 'conflict'
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:settle(),range(2)))
    assert results.count(True)==1 and results.count('conflict')==1
    assert c['runs'].load(c['request'].run_id)['checkpointVersion']==candidate['checkpointVersion']+1
