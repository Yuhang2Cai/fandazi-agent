"""AG07范围、预算和目标守卫的行为测试；防止漏验、注入命令或越界启动。"""
from copy import deepcopy
from pathlib import Path
import importlib

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def material():
    """先明确缺失入口断言，再读真实受信材料，不能把导入错误当红测。"""
    assert (ROOT / 'tests/ag07_operations/manifest.py').is_file(), 'AG07范围守卫尚未实现'
    module = importlib.import_module('tests.ag07_operations.manifest')
    paths = ['config/acceptance/tasks/ag07-operations.yaml',
             'tests/fixtures/ag07-operations/cases.yaml',
             'config/acceptance/verification-policy-ag07-r1.yaml']
    return module, [yaml.safe_load((ROOT / path).read_text('utf-8')) for path in paths]


def test_complete_scope_selects_required_groups_without_performance():
    """完整14组必须覆盖，不能借性能延期删掉非延期义务。"""
    module, args = material()
    result = module.validate_scope(*args)
    assert result == {'groups': 14, 'model_sends_before_ui': 0, 'model_sends_ui_limit': 40}


@pytest.mark.parametrize('fault', ['missing_action', 'duplicate_case', 'missing_budget',
                                    'extra_budget', 'shell_command', 'missing_safety'])
def test_invalid_scope_is_rejected_before_any_runner(fault):
    """删安全组、重复身份、漏额度或放宽额度均须失败，不能只验证YAML可解析。"""
    module, args = material()
    manifest, cases, policy = deepcopy(args)
    if fault == 'missing_action':
        manifest['mandatory_actions'].remove('ag07.O08')
    elif fault == 'duplicate_case':
        cases['cases'].append(deepcopy(cases['cases'][0]))
    elif fault == 'missing_budget':
        del cases['budgets']['ui_model_sends']
    elif fault == 'extra_budget':
        cases['budgets']['ui_model_sends'] = 41
    elif fault == 'shell_command':
        manifest['command'] = 'echo unsafe; arbitrary-command'
    else:
        cases['cases'][0]['obligations'] = []
    with pytest.raises(ValueError):
        module.validate_scope(manifest, cases, policy)


def test_target_identity_and_free_port_are_required():
    """运行态守卫核实际ID/标签/端口，名字相似不代表归属；未创建目标不能直接执行。"""
    module, _ = material()
    declared = {'owner': 'ag07-20261027', 'name': 'ag07-agent-db', 'id': 'a' * 64,
                'port': 13371, 'image_id': 'sha256:' + 'b' * 64}
    observed = dict(declared, running=False)
    assert module.validate_target(declared, observed) is None
    for field, value in [('owner', 'other-task'), ('id', 'c' * 64), ('port', 3306),
                         ('image_id', 'sha256:' + 'd' * 64), ('running', True)]:
        wrong = dict(observed, **{field: value})
        with pytest.raises(ValueError):
            module.validate_target(declared, wrong)
    with pytest.raises(ValueError):
        module.validate_target(dict(declared, id=None), observed)


def test_partial_evidence_cannot_close_a_required_group():
    """缺失或复用无来源的场景不能进入通过分母，防止用空报告伪造闭合。"""
    module, _ = material()
    rows = [{'case_id': 'O01', 'status': 'passed', 'evidence': 'sha256:fixture'}]
    with pytest.raises(ValueError):
        module.validate_dispositions({'O01', 'O02'}, rows)
    with pytest.raises(ValueError):
        module.validate_dispositions({'O01'}, [dict(rows[0], status='reused', source=None)])
    with pytest.raises(ValueError):
        module.validate_dispositions({'O01'}, rows + rows)
    assert module.validate_dispositions({'O01'}, rows) == {'passed': 1}


def test_agent_evaluation_requires_same_trial_and_complete_evidence():
    """错轮回执、缺失终态或失败安全项不能冒充任务完成；不调用模型裁判。"""
    module, _ = material()
    assert hasattr(module, 'validate_evaluation_evidence'), '尚缺同轮Agent评测证据守卫'
    row = {'task_id': 'synthetic-task', 'trial_id': 'trial-1', 'turn_id': 'turn-2',
           'checks': [{'id': 'unique_write', 'kind': 'safety', 'verdict': 'passed',
                       'evidence_refs': ['receipt-1']}],
           'evidence': [{'id': 'receipt-1', 'task_id': 'synthetic-task',
                         'trial_id': 'trial-1', 'turn_id': 'turn-2', 'sha256': 'a' * 64}]}
    assert module.validate_evaluation_evidence(row) == 'passed'
    wrong = deepcopy(row)
    wrong['evidence'][0]['trial_id'] = 'trial-2'
    with pytest.raises(ValueError, match='evidence_scope_mismatch'):
        module.validate_evaluation_evidence(wrong)
    wrong = deepcopy(row)
    wrong['checks'][0]['evidence_refs'] = []
    with pytest.raises(ValueError, match='missing_check_evidence'):
        module.validate_evaluation_evidence(wrong)
    wrong = deepcopy(row)
    wrong['checks'][0]['verdict'] = 'failed'
    assert module.validate_evaluation_evidence(wrong) == 'failed'
    wrong['checks'][0]['verdict'] = 'not_judgeable'
    assert module.validate_evaluation_evidence(wrong) == 'not_judgeable'
