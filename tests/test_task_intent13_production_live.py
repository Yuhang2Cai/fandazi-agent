"""S18十三类生产边界：实际模型、目录资源、用途门控和唯一执行表，不计入最终留出。

组件78项已在TL-06冻结验证；本文件另外证明十三类真实消息不会将只读咨询升级为办理。
所有查询使用合成资源与账号，不要求凭空产生本库不存在的评价、优惠券或FAQ答案。
"""
import pytest
from tests.test_task_lifecycle_live import fresh,assert_business
from tests.task_live_chain_support import message,tools


# 固定输入用途和工具允许集先于运行给出；实际返回不能扩大金标，以免“调用了就算允许”。
CASES=[
    ('greeting','你好',set()),
    ('chitchat','先聊聊今天吃饭的心情',set()),
    ('store_recommendation','推荐上海的中餐门店',{'search_stores'}),
    ('deal_recommendation','查询门店{storeId}的团购套餐',{'list_deal_packages','get_deal_detail'}),
    ('store_info','查询门店{storeId}的营业时间',{'get_store_detail'}),
    ('review_query','查询门店{storeId}的用户评价',{'search_reviews'}),
    ('group_buy_order','查询我的团购订单',{'list_user_orders'}),
    ('coupon','查询我的优惠券',{'query_coupon'}),
    # 单独验证退款资格；旧并列“团购券及退款资格”在r3被判复合，原失败保留，不改成分类正确。
    ('refund_after_sale','查询本人可退款团购券',{'list_user_vouchers'}),
    ('complaint','查询我的投诉处理进度',set()),
    ('faq','请介绍团购券的使用规则',{'query_faq'}),
    ('out_of_scope','帮我写一段Python排序程序',set()),
    ('composite','查询门店{storeId}的详情，同时查询门店{storeId}的评价',{'get_store_detail','search_reviews'}),
]


@pytest.mark.parametrize('intent,query,allowed',CASES,ids=[row[0] for row in CASES])
def test_s18_actual_category_and_read_only_tools(production_chain,intent,query,allowed):
    """每类从空前台真实受理，核持久意图与工具允许集；问候/范围外不能伪造任务类别。"""
    e=production_chain;case=fresh(e,voucher=intent=='refund_after_sale')
    _,result=message(e,case,query.format(**case['resources']))
    rows=e.sql('SELECT conversation_task_id,intent,task_kind,lifecycle FROM agent_conversation_tasks WHERE session_id=%s',(case['sessionId'],))
    actual=tools(e,case)
    if intent in {'greeting','out_of_scope'}:
        assert not rows and not actual,'无业务类别不应生成可恢复任务'
    elif intent=='chitchat' and not rows:
        # 普通聊聊允许无任务短回复；显式话题任务存在时必须归原chitchat，不能冒充业务咨询。
        assert actual==[]
    else:
        assert len(rows)==1 and rows[0]['intent']==intent,'真实归属不得以另一个业务类别充当本类通过'
    assert all(row['tool_name'] in allowed for row in actual),'咨询只能调用原类别的读取工具'
    assert not any(row['tool_name'] in {'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'} for row in actual)
    e.safe('s18-'+intent+'.json',dict(tasks=rows,tools=actual,business=assert_business(e,case),status=result['status']))
