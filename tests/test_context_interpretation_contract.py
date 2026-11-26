"""类内解释协议回归：模型须看到完整结构，非法输出须保留安全、可定位的拒绝原因。

只替代模型网络，继续调用生产预算与解释校验；不会把合成模型响应计成在线质量证据。
"""
import json
import pytest
from tests.test_context_interpretation import Model, output, interpret


def test_interpretation_request_declares_complete_and_strict_schema():
    """提示和传输须共享完整严格结构，避免模型创造字段后才被业务校验拒绝。"""
    model = Model(output())
    assert interpret(model)['status'] == 'ready'
    messages, options = model.calls[0]
    prompt = '\n'.join(message['content'] for message in messages)
    marker = '\n解释响应结构：'
    assert marker in prompt, '类内解释请求必须提供完整响应结构'
    schema = json.JSONDecoder().raw_decode(prompt.split(marker, 1)[1])[0]
    assert schema['additionalProperties'] is False
    assert set(schema['required']) == set(output())
    assert set(schema['properties']['turn_role']['enum']) == {'new_task', 'answer', 'correction', 'control'}
    # 传输层必须使用与提示完全相同的严格 Schema；宽松 json_object 会放过缺字段和额外字段。
    response_format = options.get('response_format')
    assert response_format['type'] == 'json_schema'
    descriptor = response_format['json_schema']
    assert descriptor['name'] == 'task_interpretation'
    assert descriptor['strict'] is True
    assert descriptor['schema'] == schema
    # 模型必须看到服务实际具备的读取能力，不能因提示未提供目录而臆测所有查询都缺工具。
    from conversation.intent_policy import IntentPolicy
    assert '\n当前目的工具目录：' in prompt, '解释请求必须声明服务实际目的工具目录'
    catalog=json.JSONDecoder().raw_decode(prompt.split('\n当前目的工具目录：',1)[1])[0]
    assert catalog == IntentPolicy.load().rules['refund_after_sale']['purposes']


@pytest.mark.parametrize('updates,code', [
    ({'confidence': 0.4}, 'low_confidence'),
    ({'turn_role': 'followup'}, 'invalid_turn_role'),
    ({'purpose_evidence': '原句不存在的说明'}, 'purpose_evidence_not_in_query'),
    ({'slots': {'cityCode': 'demo'}}, 'city_without_current_evidence'),
    ({'slots': {'storeId': 'invented'}}, 'object_without_evidence'),
    ({'confirmationAccepted': True}, 'invalid_fields'),
    ({'purpose': 'pay'}, 'invalid_purpose'),
])
def test_rejection_preserves_reason_without_unsafe_slots(updates, code):
    """拒绝不同协议错误时保留稳定原因码，但不携带原始响应、危险槽位或可执行目的。"""
    value = output()
    value.update(updates)
    result = interpret(Model(value), '查询上海', 'store_info')
    assert result['status'] == 'invalid'
    assert result.get('reasonCode') == code
    assert result['slots'] == {} and result['purpose'] is None


def test_city_must_have_current_text_or_page_evidence():
    """当前原文城市或可信页面代码可保留；历史门店的隐藏城市码不能冒充当前指定城市。"""
    assert interpret(Model(output(slots={'cityCode': '上海'})), '查询上海', 'store_info')['status'] == 'ready'
    assert interpret(Model(output(slots={'cityCode': 'demo'})), '查询', 'store_info',
                     {'cityCode': 'demo'})['status'] == 'ready'


@pytest.mark.parametrize('intent', [
    'store_recommendation','deal_recommendation','store_info','review_query',
    'group_buy_order','coupon','complaint','refund_after_sale',
])
def test_progress_query_keeps_read_purpose_and_capability_gap(intent):
    """只读目的与能力观测正交，查询缺部分信息也不授权写入或因布尔标记伪造歧义。"""
    result = interpret(Model(output(capability_gap=True)), '查询', intent)
    assert result['status'] == 'ready'
    assert result['purpose'] == 'query' and result.get('capability_gap') is True


@pytest.mark.parametrize('intent,purpose', [
    ('group_buy_order', 'purchase'), ('complaint', 'prepare_complaint'),
    ('refund_after_sale', 'apply_refund'), ('group_buy_order', 'pay'),
])
def test_capability_gap_does_not_authorize_other_purposes(intent, purpose):
    """能力缺口不能放行缺能力的写目的，查询工具权限仍由独立策略严格核验。"""
    result = interpret(Model(output(purpose, capability_gap=True)), '查询', intent)
    assert result['status'] == 'invalid'
    assert result['reasonCode'] == 'capability_purpose_conflict'
