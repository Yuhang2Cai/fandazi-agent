"""会话配置测试：错误开关及未授权生产留存必须拒绝，不能默默开始采集。"""
from pathlib import Path
import copy
import yaml
import pytest
from conversation.settings import load_settings


def test_default_features_do_not_collect_or_inject(monkeypatch):
    """默认配置的四个开关全关闭，空预算 profile 不能被当作可在线运行模型的配置。"""
    monkeypatch.delenv("CONVERSATION_CONTEXT_CONFIG",raising=False)
    assert not any(load_settings()["features"].values())
    assert load_settings()["budget"]["profiles"]=={}


@pytest.mark.parametrize("case",["production","missing_deployment_marker","string_boolean","injection_without_ledger"])
def test_invalid_or_unauthorized_configuration_fails_closed(tmp_path,monkeypatch,case):
    """分别固定错误来源，防止一种无关的配置错误掩盖其他授权校验。"""
    monkeypatch.delenv("CONVERSATION_CONTEXT_CONFIG",raising=False)
    settings=copy.deepcopy(load_settings())
    monkeypatch.delenv("CONVERSATION_SYNTHETIC_ONLY",raising=False)
    if case=="production":
        settings["environment"]="production";settings["features"]["collect_events"]=True
        monkeypatch.setenv("CONVERSATION_SYNTHETIC_ONLY","1")
    elif case=="missing_deployment_marker":settings["features"]["collect_events"]=True
    elif case=="string_boolean":settings["features"]["collect_events"]="false"
    else:settings["features"]["inject_context"]=True
    source=tmp_path/"settings.yaml"
    source.write_text(yaml.safe_dump(settings),encoding="utf-8")
    with pytest.raises(ValueError):load_settings(source)


def test_synthetic_collection_requires_explicit_environment_and_deployment_marker(tmp_path,monkeypatch):
    """合法正例确保实现不是拒绝所有配置；采集授权不自动开启模型绑定。"""
    monkeypatch.delenv("CONVERSATION_CONTEXT_CONFIG",raising=False)
    settings=load_settings();settings["features"]["collect_events"]=True
    source=tmp_path/"settings.yaml";source.write_text(yaml.safe_dump(settings),encoding="utf-8")
    monkeypatch.setenv("CONVERSATION_SYNTHETIC_ONLY","1")
    assert load_settings(source)["features"]==dict(collect_events=True,inject_context=False,deterministic_binding=False,model_binding=False)


def test_invalid_budget_profile_rejected_during_settings_load(tmp_path):
    """配置中出现预算时启动即校验，避免非法窗口一直潜伏到第一次在线请求。"""
    settings=load_settings();settings['budget']['profiles']={'fast_classify':{'model':'未核实模型'}}
    source=tmp_path/'invalid-budget.yaml';source.write_text(yaml.safe_dump(settings),encoding='utf-8')
    with pytest.raises(ValueError):load_settings(source)


@pytest.mark.parametrize('case',['missing_profiles','binding_without_injection','failed_model_quality'])
def test_injection_cannot_start_with_partial_budget_or_failed_quality(tmp_path,monkeypatch,case):
    """生产装配前拒绝缺预算、半开启解析和未达门槛的模型自动绑定，不偷偷沿旧工作流执行。"""
    from tests.test_context_session import settings as profiles
    settings=load_settings();settings['features'].update(collect_events=True,inject_context=True)
    monkeypatch.setenv('CONVERSATION_SYNTHETIC_ONLY','1')
    if case=='binding_without_injection':settings['features'].update(inject_context=False,deterministic_binding=True)
    if case=='failed_model_quality':
        settings['budget'].update(profiles(window_tokens=200000)['budget'])
        settings['budget']['profiles']['summary']=copy.deepcopy(settings['budget']['profiles']['reply'])
        settings['features'].update(deterministic_binding=True,model_binding=True)
    source=tmp_path/'incomplete-injection.yaml';source.write_text(yaml.safe_dump(settings),encoding='utf-8')
    with pytest.raises(ValueError):load_settings(source)
