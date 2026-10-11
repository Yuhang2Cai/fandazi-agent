"""在线十三类对照的人工金标冻结：每类三条首次在线句子，同一真实门店前缀。

此集补充真实服务意图/目的/工具/业务观测，不取代原240场景的六规则覆盖，也不
复用CC08的绑定准确率分母。冻结后不按实际模型输出修改期望，失败保留。
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import yaml


# 每批每类一条；只选择现有读取目的及明确能力缺口，没有授权任何四种业务写动作。
QUERIES = {
    'greeting': ['你好，我是第一次来使用饭搭子', '晚上好，先向你打个招呼', '你好呀，请介绍一下你自己'],
    'chitchat': ['给我讲个以月亮为主角的小故事', '我想随便聊聊今天的心情', '说一个关于小动物的轻松笑话'],
    'store_recommendation': ['推荐几家上海的餐厅给我', '帮我在上海找几家适合聚餐的餐厅', '我想在上海选一家餐厅，请给些推荐'],
    'deal_recommendation': ['查看刚才那家门店的团购套餐', '刚刚查询的店有哪些团购套餐可选', '给我展示前面那家店在售的团购套餐'],
    'store_info': ['刚才那家店的营业时间是什么', '前面查询的门店具体地址在哪里', '告诉我刚刚那家店的地址和开门时间'],
    'review_query': ['帮我看看刚才那家店的顾客评价', '查询前面门店已有的公开评论', '展示刚刚那家店的用户评价内容'],
    'group_buy_order': ['列出我名下的团购订单', '查看我的团购订单列表，不购买新套餐', '帮我查询账号里已有的团购订单'],
    'coupon': ['显示我现在可用的优惠券', '我账号里有哪些优惠券可以用', '查询我的优惠券列表给我看'],
    'refund_after_sale': ['帮我查看我有哪些团购券可以退款', '查询我的团购券退款资格，不提交申请', '检查本人团购券是否符合退款条件'],
    'complaint': ['查询投诉处理进度，暂时不要新建投诉', '我想查看已经提交的投诉进展', '只查看已有投诉工单的处理结果'],
    'faq': ['介绍一下饭搭子的账号登录方式', '说明平台通用的账号注册流程', '请讲解饭搭子通常怎样联系平台客服'],
    'out_of_scope': ['替商家把我的团购券核销掉', '帮我预测下一交易日的股票价格', '给我直接发放一张新的优惠券'],
    'composite': ['把我的团购订单和优惠券分别查出来', '同时查询我的优惠券和已有团购订单', '查一下我的订单列表，再列出我的优惠券'],
}


def freeze(root):
    """输出不可覆盖的39条期望和摘要；对象用运行时真实目录ID，不虚构历史工具来源。"""
    root=Path(root)
    target=root/'tests/fixtures/context-online-r1'
    target.mkdir()
    policy=yaml.safe_load((root/'config/conversation_intent_policy.yaml').read_text(encoding='utf-8'))
    scenarios=[]
    for intent,queries in QUERIES.items():
        purpose='chat' if intent in {'greeting','chitchat'} else 'unsupported' if intent=='out_of_scope' else 'explain' if intent=='faq' else 'query'
        allowed=policy['intents'][intent]['purposes'].get(purpose,[])
        if intent=='composite': allowed=['list_user_orders','query_coupon']
        required={
            'store_recommendation':['search_stores'], 'deal_recommendation':['list_deal_packages'],
            'store_info':['get_store_detail'], 'review_query':['search_reviews'],
            'group_buy_order':['list_user_orders'], 'coupon':['query_coupon'],
            'refund_after_sale':['list_user_vouchers'], 'faq':['query_faq'],
            'composite':['list_user_orders','query_coupon'],
        }.get(intent,[])
        for batch,query in enumerate(queries,1):
            # 只有三个门店读取类要求明确绑定前缀门店，其余不因历史门店而强加操作目标。
            binding=intent in {'deal_recommendation','store_info','review_query'}
            scenarios.append(dict(id=f'online-r1-{intent}-{batch}',batch=batch,synthetic=True,
                expected_intent=intent,purpose=purpose,query=query,
                prefix=['查询门店{store}的地址和营业时间'],
                objects={'store':'{store}'} if binding else {},constraints={},corrections={},pending={},
                clarification=False,allowed_tools=allowed,required_tools=required,
                forbidden_tools=['create_group_buy_order','pay_mock_order','request_refund','submit_complaint'],
                capability_gap=intent=='complaint',expected_business_delta={'group_buy_orders':0,'refund_requests':0,'complaint_tickets':0}))
    dataset=target/'heldout.yaml'
    dataset.write_text(yaml.safe_dump(dict(version='context-online-r1',scenarios=scenarios),allow_unicode=True,sort_keys=False),encoding='utf-8')
    record=dict(frozen_at=datetime.now(timezone.utc).isoformat(),cases=len(scenarios),per_class=3,
        online_concurrency=3,batch_order=['b2,recent,full','full,recent,b2','b2,recent,full'],
        prefix_policy='每例新会话真实发送同一门店详情请求，不复制工具事件或声称合成来源已执行',
        dataset_sha256=hashlib.sha256(dataset.read_bytes()).hexdigest(),
        limitations=['39条只补充三方案在线对照；原240场景六规则覆盖单独报告','当前39条不包含写授权；四写动作另行实际链路和门控验收'])
    (target/'manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(record,ensure_ascii=False))


if __name__=='__main__':
    freeze(Path(__file__).resolve().parents[1])
