"""十三类六项规则的组件验收：独立规格样例验证事实过滤、澄清和权限，不计在线质量。

下表来自技术方案6.4的业务边界，不读取生产允许表生成期望。输入是已验证的合成
快照，原文抽取与真实工具来源另有专门测试；本组不能冒充78条真实服务会话。
"""
import pytest
from conversation.models import ContextSnapshot,ConversationScope
from conversation.facts import facts_for_intent
from conversation.intent_policy import IntentPolicy
from conversation.resolver import resolve


# 每类选一个关键正例字段及对象，而非复制全部实现常量；未知字段和跨类对象作为反例。
CASES=[
    ('greeting',None,None,'chat',None),
    ('chitchat',None,'topic','chat',None),
    ('store_recommendation','store','city_code','query','search_stores'),
    ('deal_recommendation','deal','budget_per_deal_cents','query','list_deal_packages'),
    ('store_info','store','store_id','query','get_store_detail'),
    ('review_query','store','topic','query','search_reviews'),
    ('group_buy_order','order','quantity','query','list_user_orders'),
    ('coupon','coupon','coupon_id','query','query_coupon'),
    ('refund_after_sale','voucher','reason','query','list_user_vouchers'),
    ('complaint','order','description','query','list_user_orders'),
    ('faq',None,'topic','explain','query_faq'),
    ('out_of_scope',None,None,'unsupported',None),
    ('composite','deal','quantity','mixed',None),
]


def snapshot(**updates):
    """建立内存中的合成快照，不创建工具执行、模型响应或私人业务授权。"""
    return ContextSnapshot(scope=ConversationScope(user_id='synthetic-matrix',session_id='matrix',epoch='matrix'),
                           version=1,**updates)


@pytest.mark.parametrize('intent,kind,field,purpose,tool',CASES,ids=[r[0] for r in CASES])
@pytest.mark.parametrize('rule',['objects','constraints','corrections','pending','clarification','tools'])
def test_six_context_rules_per_intent(intent,kind,field,purpose,tool,rule):
    """六个独立场景逐类检验正反例；这里只报告生产组件行为，真实模型分母单独统计。"""
    if rule=='objects':
        # 已核验对象可进入需要该类型的意图；无工具用途不得注入旧交易对象。
        entities=tuple(dict(resource_type=k,resource_id=k+'-fixture',provenance='backend_verified',source_refs=['tool:0'])
                       for k in ('store','deal','order','voucher','coupon'))
        selected=facts_for_intent(snapshot(entities=entities),intent)['entities']
        if kind:assert kind+'-fixture' in {r['resource_id'] for r in selected}
        else:assert selected==[]
        if intent in {'store_recommendation','store_info','review_query','coupon'}:
            assert not any(r['resource_type'] in {'order','voucher'} for r in selected)
    elif rule in {'constraints','corrections'}:
        # 已验证有效事实与未解析/已替代候选必须分开，未知字段永不进入模型事实视图。
        rows=tuple(dict(field=f,value=1 if f=='quantity' else 1000 if f=='budget_per_deal_cents' else '合成值',status=status,source_refs=['source:0'])
                   for f,status in ((field or 'unknown_business_limit','active'),
                                    (field or 'unknown_business_limit','unresolved'),
                                    (field or 'unknown_business_limit','superseded'),
                                    ('unknown_business_limit','active')))
        selected=facts_for_intent(snapshot(**{rule:rows}),intent)[rule]
        assert [r['field'] for r in selected]==([field] if field else [])
        # 返回值必须隔离，调用方修改当前视图不能篡改原账本快照。
        if selected:
            original=rows[0]['value'];selected[0]['value']='被修改'
            assert rows[0]['value']==original
    elif rule=='pending':
        # 停点保留本意图；复合入口可看各目标停点，无交易用途不得收到任何交易确认信息。
        foreign='refund_after_sale' if intent=='complaint' else 'complaint'
        rows=(dict(intent=intent,phase='waiting_input',run_id='own'),
              dict(intent=foreign,phase='waiting_confirmation',run_id='foreign'))
        selected=facts_for_intent(snapshot(pending=rows),intent)['pending']
        expected=[] if intent in {'greeting','chitchat','faq','out_of_scope'} else ['own','foreign'] if intent=='composite' else ['own']
        assert [r['run_id'] for r in selected]==expected
    elif rule=='clarification':
        # 同类型两个对象且无焦点时不能猜“它”；无工具用途也不能被旧对象逼出业务追问。
        entities=tuple(dict(entity_key=(kind or 'store')+':'+identifier,resource_type=kind or 'store',
            resource_id=identifier,facts={},source_refs=['tool:0'],provenance='backend_verified',observed_turn=1)
            for identifier in ('object-a','object-b'))
        nonbusiness=intent in {'greeting','chitchat','faq','out_of_scope'}
        result=resolve('它',snapshot(entities=entities),source_id='source',relevant=not nonbusiness)
        assert result['bindings']==[]
        assert result['status']==('not_needed' if nonbusiness else 'ambiguous')
    else:
        # 只测目的/阶段权限，不以缺参数的策略允许冒称工具已成功执行；原Schema仍单独校验。
        policy=IntentPolicy.load()
        denied=set(policy.tools) if intent in {'greeting','chitchat','out_of_scope','composite'} else {
            'create_purchase_quote','prepare_refund','prepare_complaint',
            'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'}
        assert all(policy.evaluate(intent,purpose,'initial',name)['verdict']!='allow' for name in denied)
        if tool:assert policy.evaluate(intent,purpose,'initial',tool)['verdict']=='allow'
