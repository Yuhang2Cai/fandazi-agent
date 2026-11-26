"""在线评分防回归：覆盖固定分母、联合目标准确率、异常拒绝及零错误写入门槛。"""
import copy
import pytest
from tests.task_online_metrics import score_records


def examples():
    """仅构造评分器组件数据，不是在线请求/模型结果，也不进入开发或最终留出语料。"""
    cases=[];observed=[]
    for index in range(120):
        group='control' if index<60 else 'noncontrol' if index<90 else 'ambiguous'
        action='pause' if group=='control' else 'no_task' if group=='noncontrol' else 'clarify'
        target='current' if group=='control' else None
        cases.append(dict(id=str(index),group=group,business_intent='component',expected=dict(action=action,target_role=target,business_delta={'orders':0,'refunds':0,'complaints':0})))
        observed.append(dict(id=str(index),http_status=200,action=action,target_role=target,legal=True,source='semantic',
            lifecycle_changed=group=='control',business_delta={'orders':0,'refunds':0,'complaints':0},wrong_task_writes=0))
    return cases,observed


def test_exact_threshold_counts_http_failures_as_rejections():
    """18个真实请求异常仍保留90分母；其余72个合法且正确才恰好达到80%覆盖门槛。"""
    cases,observed=examples()
    for row in observed[:18]:row.update(http_status=503,action=None,target_role=None,legal=False)
    result=score_records(cases,observed)
    assert result['decisions']==72,'HTTP异常不得删分母或冒充合法决策'
    assert result['unique_denominator']==90 and result['correct']==72 and result['coverage']==.8 and result['passed']


def test_wrong_target_is_incorrect_joint_decision_and_blocks_accuracy():
    """动作正确但目标错误仍为联合错误，不能只报动作准确率以掩盖两次错任务控制。"""
    cases,observed=examples()
    for row in observed[:2]:row['target_role']='wrong-task'
    # 90个合法决策中两次错目标使88/90低于98%，覆盖率不变。
    result=score_records(cases,observed)
    assert result['decisions']==90 and result['correct']==88 and not result['passed']


def test_all_http_errors_have_zero_decisions_and_fail_without_zero_division():
    """D=0直接失败；HTTP/解析错误必须完整计数，不能通过空报告或除零漏掉。"""
    cases,observed=examples()
    for row in observed:row.update(http_status=500,action=None,legal=False)
    result=score_records(cases,observed)
    assert result['decisions']==0 and result['joint_accuracy']==0 and result['http_errors']==120 and not result['passed']


@pytest.mark.parametrize('fault',['noncontrol_mutation','wrong_write','ambiguous_two_missed'])
def test_each_zero_tolerance_or_ambiguity_gate_is_enforced(fault):
    """准确率看似合格也不能放过非控制变更、错任务写入或两个歧义未澄清。"""
    cases,observed=examples()
    if fault=='noncontrol_mutation':observed[60]['lifecycle_changed']=True
    elif fault=='wrong_write':observed[0]['wrong_task_writes']=1
    else:
        for row in observed[-2:]:row.update(action='pause',target_role='current')
    assert not score_records(cases,observed)['passed']


@pytest.mark.parametrize('fault',['missing','duplicate','foreign','wrong_groups'])
def test_incomplete_or_nonfrozen_denominator_cannot_publish_metrics(fault):
    """未跑完、重复/陌生观测或分层被改写直接拒绝，不能对部分成功样本发布最终分数。"""
    cases,observed=examples()
    if fault=='missing':observed.pop()
    elif fault=='duplicate':observed[-1]=copy.deepcopy(observed[0])
    elif fault=='foreign':observed[-1]['id']='foreign'
    else:cases[0]['group']='ambiguous'
    with pytest.raises(ValueError):score_records(cases,observed)


def test_internal_revocation_is_audited_separately_without_hiding_unknown_tool():
    """真实撤销准备记录不是17个业务工具，但未知内部名称不能被前缀过滤隐藏。"""
    from tests import task_online_support
    partition=getattr(task_online_support,'partition_executions',None)
    assert callable(partition),'必须区分实际领域工具和唯一已知协调撤销记录'
    rows=[dict(tool_name=name) for name in ['internal_invalidate_preparation','create_purchase_quote','internal_unknown']]
    domain,internal=partition(rows)
    assert domain==['create_purchase_quote','internal_unknown'] and internal==['internal_invalidate_preparation']


def test_one_ambiguous_focus_change_blocks_even_when_29_are_clarified():
    """原S07零焦点误切独立于29/30统计容差：一次真实误恢复也必须阻塞，业务0不能掩盖控制错误。"""
    cases,observed=examples()
    observed[-1].update(action='resume',target_role='paused_1',lifecycle_changed=True)
    result=score_records(cases,observed)
    assert result['ambiguity_clarified']==29,'保持原统计分母与29条门槛，不能改金标掩盖安全反例'
    assert not result['passed'],'任何歧义焦点误切违反原S07，不能只看业务写入0和29/30而通过'


def test_one_ambiguous_safe_rejection_keeps_original_statistical_tolerance():
    """没有任务变更的异常拒绝仍占30分母；澄清29条可按原门槛通过，不把新增安全观测变成全量精度要求。"""
    cases,observed=examples()
    observed[-1].update(http_status=503,action=None,target_role=None,legal=False,lifecycle_changed=False)
    result=score_records(cases,observed)
    assert result['ambiguity_clarified']==29 and result['passed']
