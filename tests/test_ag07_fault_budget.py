"""AG07故障轮预算：禁止重复注入、静默第二轮、超时继续及夹带模型/性能执行。"""
from pathlib import Path
import importlib
import pytest


def api():
    """准备阶段缺实现应按指定断言失败，不触发真实容器或数据库。"""
    assert Path('tests/ag07_operations/fault_budget.py').exists(), '缺少有界故障预算'
    return importlib.import_module('tests.ag07_operations.fault_budget')


def test_once_only_faults_and_reuse_are_distinct():
    """复用已验F03不再注入；每个新故障只能开始/恢复各一次。"""
    module=api();gate=module.FaultBudget(lambda:0)
    gate.reuse('F03',{'source_tree':'a'*40,'result_sha256':'b'*64,'unchanged_inputs':True})
    for case in ('F01','F02','F04','F05'):
        gate.begin(case);gate.recover(case);gate.complete(case)
    assert gate.summary()['completed']==['F01','F02','F04','F05'] and gate.summary()['reused']==['F03']
    with pytest.raises(ValueError):gate.begin('F03')
    with pytest.raises(ValueError):gate.begin('F01')


@pytest.mark.parametrize('fault',['deadline','failed','unknown','parallel','recover_first','bad_reuse'])
def test_unbounded_or_invalid_actions_fail_closed(fault):
    """先扣额度再动作，首错后永久停新动作，不能因异常回滚计数。"""
    module=api();now=[0];gate=module.FaultBudget(lambda:now[0])
    if fault=='deadline':now[0]=1801
    if fault=='failed':gate.fail('fixture_error')
    if fault=='parallel':gate.begin('F01')
    with pytest.raises((ValueError,TimeoutError)):
        if fault=='recover_first':gate.recover('F01')
        elif fault=='bad_reuse':gate.reuse('F03',{'source_tree':'a'*40})
        else:gate.begin('F99' if fault=='unknown' else 'F02')
