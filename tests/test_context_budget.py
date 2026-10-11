"""CC-05 计量测试：固定合成窗口，校验完整请求及预留，不冒充部署窗口校准。"""
from pathlib import Path
import importlib
import pytest


@pytest.fixture
def api():
    """先以明确缺模块断言建立红测，之后使用预算公共接口。"""
    assert Path(__file__).resolve().parents[1].joinpath('conversation/budget.py').is_file(), 'CC-05 尚未实现预算模块'
    return importlib.import_module('conversation.budget')


def profile(api,**changes):
    """该窗口只用于人工可复核的合成验收，实际部署不得继承这个模型名。"""
    values=dict(model='synthetic-test',window_tokens=20000,output_tokens=200,wrapper_tokens=20,
        transient_tokens=100,safety_tokens=32,estimator_version='utf8-bytes-upper-bound-r1',
        window_verified=True,verification_ref='synthetic-fixture-r1',recent_turns=2,
        middle_tool_result_max_tokens=40,facts_max_tokens=8000)
    return api.BudgetProfile(**{**values,**changes})


def test_complete_request_includes_json_tools_and_reservations(api):
    """工具定义及 JSON 包装均计量；输出、瞬时结果和误差不能只写在配置不扣除。"""
    budget=api.ModelBudget(profile(api),tool_definitions=({'type':'function','function':{'name':'synthetic_read','description':'合成工具定义'}},))
    payload=budget.request(({'role':'user','content':'三个人，人均八十元'},))
    measured=budget.measure(payload)
    assert measured['input_tokens']==len(api.serialize_request(payload).encode('utf-8'))+20
    assert measured['total_tokens']==measured['input_tokens']+200+100+32
    assert measured['window_tokens']==20000 and measured['fits']
    assert payload['tools'][0]['function']['name']=='synthetic_read'


@pytest.mark.parametrize('changes',[{'window_tokens':True},{'output_tokens':0},{'wrapper_tokens':-1},
    {'window_verified':False},{'verification_ref':''},{'estimator_version':'characters-divided-by-four'},
    {'window_tokens':100,'output_tokens':200},{'recent_turns':0},{'facts_max_tokens':0}])
def test_invalid_unverified_budget_rejected_before_call(api,changes):
    """非法类型、未验证窗口、未知计量器和无法容纳最小请求的配置拒绝启用。"""
    with pytest.raises(ValueError):profile(api,**changes)


def test_chinese_emoji_count_bytes_and_exact_boundary(api):
    """中文/表情不除四，窗口等于实际占用可发，少一个单位必须拒绝。"""
    budget=api.ModelBudget(profile(api))
    request=budget.request(({'role':'user','content':'退款🍜'},))
    used=budget.measure(request)['total_tokens']
    assert api.count_text('退款🍜')==10
    assert api.ModelBudget(profile(api,window_tokens=used)).measure(request)['fits']
    assert not api.ModelBudget(profile(api,window_tokens=used-1)).measure(request)['fits']


def test_profile_loading_needs_explicit_deployment_and_callsite(api):
    """空配置拒绝对应调用；不同调用入口各有自己的验证记录和输出额度。"""
    with pytest.raises(ValueError):api.load_profile({'budget':{'profiles':{}}},'fast_classify')
    config={'budget':{'profiles':{'fast_classify':profile(api).model_dump()}}}
    assert api.load_profile(config,'fast_classify').output_tokens==200
    with pytest.raises(ValueError):api.load_profile(config,'heavy_classify')
