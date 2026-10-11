"""CC-09 十三类目的/阶段/目标工具门控测试：查询不签发授权，复合目标不能取并集。"""
from pathlib import Path
import importlib
import copy
import pytest
import yaml
from intent.models import INTENT_NAMES


@pytest.fixture
def api():
    """指定策略模块缺失作为红测，配置错误不能默默放行业务工具。"""
    assert Path(__file__).resolve().parents[1].joinpath('conversation/intent_policy.py').is_file(),'CC-09 尚未实现十三类工具策略'
    return importlib.import_module('conversation.intent_policy')


def test_complete_catalog_and_read_only_purposes(api):
    """全部十三类及现有十七工具齐备，任何查询/解释/聊天目的都不含准备或写动作。"""
    policy=api.IntentPolicy.load();assert set(policy.rules)==set(INTENT_NAMES)
    assert len(policy.tools)==17 and policy.rules['composite']['purposes']=={}
    for intent,row in policy.rules.items():
        for purpose,tools in row['purposes'].items():
            if purpose in {'query','chat','explain','unsupported'}:
                assert all(policy.tools[name]['risk']=='READ_ONLY' for name in tools)
    assert policy.evaluate('refund_after_sale','query','initial','prepare_refund')['verdict']=='deny'
    assert policy.evaluate('complaint','query','initial','submit_complaint')['verdict']=='deny'
    assert policy.evaluate('review_query','unsupported','initial','submit_complaint')['verdict']=='unsupported'


@pytest.mark.parametrize('intent',['greeting','chitchat','out_of_scope'])
def test_no_tool_intents_never_call_business_tools(api,intent):
    """问候、闲聊和范围外逐工具拒绝，不借旧未完成写目的放行。"""
    policy=api.IntentPolicy.load()
    for name in policy.tools:
        assert policy.evaluate(intent,'chat' if intent!='out_of_scope' else 'unsupported','initial',name)['verdict']!='allow'


def test_preview_requires_verified_resource_and_explicit_purpose(api):
    """准备不是普通读取；原句提及 ID 只可用于查证，核验后才允许报价/退款准备。"""
    policy=api.IntentPolicy.load();payload={'voucherId':'voucher-a'}
    proof={'resource_type':'voucher','resource_id':'voucher-a','provenance':'backend_verified','source_refs':['tool-1'],'goal_ref':None}
    assert policy.evaluate('refund_after_sale',None,'initial','prepare_refund',payload=payload)['verdict']=='clarify'
    assert policy.evaluate('refund_after_sale','prepare_refund','initial','prepare_refund',payload=payload)['verdict']=='clarify'
    assert policy.evaluate('refund_after_sale','prepare_refund','initial','prepare_refund',payload=payload,objects=[proof])['verdict']=='allow'
    assert policy.evaluate('refund_after_sale','query','initial','prepare_refund',payload=payload,objects=[proof])['verdict']=='deny'
    explicit={**proof,'provenance':'user_explicit'}
    assert policy.evaluate('store_info','query','initial','get_store_detail',payload={'storeId':'store-a'},objects=[{**explicit,'resource_type':'store','resource_id':'store-a'}])['verdict']=='allow'
    assert policy.evaluate('refund_after_sale','prepare_refund','initial','prepare_refund',payload=payload,objects=[explicit])['verdict']=='clarify'


def test_write_requires_same_action_version_confirmation(api):
    """对象解析和高置信度均不代表确认；真实确认、同动作版本和合法阶段同时满足才写。"""
    policy=api.IntentPolicy.load();payload={'voucherId':'voucher-a','confirmationGrantId':'synthetic-placeholder'}
    proof={'resource_type':'voucher','resource_id':'voucher-a','provenance':'backend_verified','source_refs':['tool-1'],'goal_ref':None}
    arguments=dict(payload=payload,objects=[proof],action_version=2,confirmed_version=1,confirmed=True)
    assert policy.evaluate('refund_after_sale','apply_refund','confirmation','request_refund',**arguments)['verdict']=='clarify'
    arguments['confirmed_version']=2;arguments['confirmed']=False
    assert policy.evaluate('refund_after_sale','apply_refund','confirmation','request_refund',**arguments)['verdict']=='clarify'
    arguments['confirmed']=True
    assert policy.evaluate('refund_after_sale','apply_refund','initial','request_refund',**arguments)['verdict']=='deny'
    assert policy.evaluate('refund_after_sale','apply_refund','confirmation','request_refund',**arguments)['verdict']=='allow'


def test_composite_requires_each_exact_goal_policy_and_resource(api):
    """地址目标不能借投诉目标权限写入，资源不能从另一目标借用，同名全局 ID 不覆盖目标。"""
    policy=api.IntentPolicy.load()
    address={'goal_id':'address','intent':'store_info','purpose':'query'}
    proof={'resource_type':'store','resource_id':'store-a','provenance':'backend_verified','source_refs':['tool-1'],'goal_ref':'address'}
    assert policy.evaluate('composite','mixed','initial','get_store_detail')['verdict']=='deny'
    assert policy.evaluate('composite','mixed','initial','prepare_complaint',goal=address)['verdict']=='deny'
    assert policy.evaluate('composite','mixed','initial','get_store_detail',goal=address,payload={'storeId':'store-a'},objects=[proof])['verdict']=='allow'
    assert policy.evaluate('composite','mixed','initial','get_store_detail',goal=address,payload={'storeId':'store-b'},objects=[{**proof,'resource_id':'store-b','goal_ref':'another'}])['verdict']=='clarify'


@pytest.mark.parametrize('case',['label','extra_label','unknown_tool','preview_in_query','unknown_purpose','version'])
def test_invalid_configuration_fails_closed(api,tmp_path,case):
    """版本、目录或工具边界错误在加载时拒绝，不能等工具执行再发现配置缺口。"""
    original=yaml.safe_load(Path(api.DEFAULT_PATH).read_text(encoding='utf-8'));value=copy.deepcopy(original)
    if case=='label':value['intents'].pop('coupon')
    elif case=='extra_label':value['intents']['invented']=value['intents']['coupon']
    elif case=='unknown_tool':value['intents']['coupon']['purposes']['query'].append('grant_coupon')
    elif case=='preview_in_query':value['intents']['coupon']['purposes']['query'].append('create_purchase_quote')
    elif case=='unknown_purpose':value['intents']['coupon']['purposes']['guess_pay']=[]
    else:value['version']='another-version'
    path=tmp_path/'policy.yaml';path.write_text(yaml.safe_dump(value),encoding='utf-8')
    with pytest.raises(ValueError):api.IntentPolicy.load(path)


def test_mutating_tool_cannot_be_configured_under_other_business_purpose(api,tmp_path):
    """准备目的也只能调用本业务准备工具，合法工具名不能借配置进入其他类。"""
    value=yaml.safe_load(Path(api.DEFAULT_PATH).read_text(encoding='utf-8'))
    value['intents']['complaint']['purposes']['prepare_complaint'].append('prepare_refund')
    path=tmp_path/'cross-business.yaml';path.write_text(yaml.safe_dump(value),encoding='utf-8')
    with pytest.raises(ValueError):api.IntentPolicy.load(path)
