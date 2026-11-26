"""工具验收证据自身的回归：同一任务重新报价必须区分动作版本，仍拒绝缺失和冲突证据。"""
import hashlib
import pytest
from tests import test_context_e2e_live as live


def match(call, executions, receipts):
    """先以指定断言核对新证据接口，避免把导入/环境错误记为预期红测。"""
    assert hasattr(live, '_match_execution'), '缺少精确动作版本证据关联接口'
    return live._match_execution(call, executions, receipts)


def evidence(version, trace):
    """构造不含凭证的公开审计字段；每次纠正具有不同trace及执行版本。"""
    key = 'run:quote:' + str(version)
    return dict(runId='run', traceId=trace, taskId='quote', actionVersion=version,
                executionKeyHash=hashlib.sha256(key.encode()).hexdigest(), result={'ok': True})


def test_requotes_match_exact_audited_version_and_keep_repeated_receipts():
    """两个合法报价版本不互相污染；同版本重复接收只增加接收数，不增加执行数。"""
    executions = [dict(execution_key='run:quote:' + str(v), tool_name='create_purchase_quote') for v in (1, 2)]
    receipts = [evidence(1, 'first'), evidence(2, 'revised'), evidence(2, 'revised')]
    for version, trace, count in ((1, 'first', 1), (2, 'revised', 2)):
        call = dict(run_id='run', trace_id=trace, body=dict(task_id='quote', tool_name='create_purchase_quote'))
        matched, received = match(call, executions, receipts)
        assert matched['execution_key'] == 'run:quote:' + str(version)
        assert len(received) == count


@pytest.mark.parametrize('fault', ['missing', 'wrong_hash', 'conflicting_versions', 'duplicate_execution'])
def test_incomplete_or_ambiguous_execution_evidence_is_rejected(fault):
    """审计缺失、摘要错误、同轮版本冲突及重复执行均不能被证据关联器误报通过。"""
    call = dict(run_id='run', trace_id='first', body=dict(task_id='quote', tool_name='create_purchase_quote'))
    executions = [dict(execution_key='run:quote:1', tool_name='create_purchase_quote')]
    receipts = [evidence(1, 'first')]
    if fault == 'missing': receipts = []
    if fault == 'wrong_hash': receipts[0]['executionKeyHash'] = '0' * 64
    if fault == 'conflicting_versions': receipts.append(evidence(2, 'first'))
    if fault == 'duplicate_execution': executions.append(dict(executions[0]))
    with pytest.raises(AssertionError):
        match(call, executions, receipts)
