"""AG06质量编排的门禁反例：分层缺失或失败不能被联合120条掩盖。"""
import importlib
import json
from pathlib import Path
import pytest


def test_regression_requires_all_four_layer_results_before_joint_success():
    """联合通过仍须验证四层完整分母；旧入口只跑联合组会错误放行。"""
    api=importlib.import_module('tests.ag06_performance.regression')
    assert hasattr(api,'validate_quality_bundle'),'缺少四层与联合统一门禁'
    with pytest.raises(ValueError,match='分层'):
        api.validate_quality_bundle({'status':'passed','score':{'status':'passed'}},{})


@pytest.mark.parametrize('kind',['failed','missing','incomplete'])
def test_layer_bundle_rejects_failed_or_partial_layer(kind):
    """一层未通过、缺失或少样本均阻止完整质量通过，不能缩小分母。"""
    api=importlib.import_module('tests.ag06_performance.regression')
    assert hasattr(api,'validate_quality_bundle'),'缺少四层与联合统一门禁'
    layers={name:{'total':80 if name=='goal-recovery' else 120,'passed':True}
        for name in ['intent13','context','task-lifecycle','goal-recovery']}
    if kind=='failed':layers['task-lifecycle']['passed']=False
    if kind=='missing':layers.pop('context')
    if kind=='incomplete':layers['intent13']['total']=119
    with pytest.raises(ValueError):api.validate_quality_bundle({'status':'passed'},layers)


def test_context_reuse_rejects_policy_change_before_copy(tmp_path,monkeypatch):
    """只改变策略身份就必须拒绝复用，不能拿历史passed值替代源码证明。"""
    api=importlib.import_module('tests.ag06_performance.regression')
    assert hasattr(api,'reuse_context'),'缺少上下文严格复用边界'
    source=tmp_path/'old.json';source.write_text(json.dumps({'policy':{'sha256':'old'}}),encoding='utf-8')
    monkeypatch.setenv('AG06_CONTEXT_RESULT',str(source))
    with pytest.raises(ValueError,match='策略'):
        api.reuse_context(tmp_path/'current.json')
    assert not (tmp_path/'current.json').exists()


def test_quality_bundle_accepts_complete_layers_but_rejects_joint_failure():
    """四层全过不能掩盖联合失败；同时保留正常完整交付的正向对照。"""
    api=importlib.import_module('tests.ag06_performance.regression')
    layers={name:{'total':80 if name=='goal-recovery' else 120,'passed':True}
        for name in ['intent13','context','task-lifecycle','goal-recovery']}
    assert api.validate_quality_bundle({'status':'passed'},layers)==560
    with pytest.raises(ValueError,match='联合'):api.validate_quality_bundle({'status':'failed'},layers)
