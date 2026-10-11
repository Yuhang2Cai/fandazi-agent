"""修复后的第二版在线合成语料冻结：每类三条首次在线句子，同一真实门店前缀。

此集补充真实服务意图/目的/工具/业务观测，不取代原240场景的六规则覆盖，也不
复用CC08的绑定准确率分母。冻结后不按实际模型输出修改期望，失败保留。
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import yaml


# 每批每类一条；只选择现有读取目的及明确能力缺口，没有授权任何四种业务写动作。
QUERIES = {'greeting': ['中午好，初次见面', '嗨，饭搭子助手', '早安，先打声招呼'],
 'chitchat': ['聊聊你喜欢的轻松话题', '讲一个关于森林的小童话', '陪我聊聊周末的心情'],
 'store_recommendation': ['在杭州可以推荐哪些餐厅', '我想找北京的聚餐餐厅，有什么推荐', '请推荐成都的餐厅'],
 'deal_recommendation': ['刚刚提到的门店有哪几种套餐', '请列出我们上一轮查过的店的在售团购套餐', '上面那家门店可购买的套餐列表是什么'],
 'store_info': ['上面门店几点开始营业', '我们刚问过的门店在哪个地址', '上一轮那家门店几点开门'],
 'review_query': ['想看上面门店的公开顾客评价', '之前查的那家门店，现有评论有哪些', '把我们刚查询过的店的已有用户评价展示出来'],
 'group_buy_order': ['展示我已经买过的团购订单记录', '把本人团购订单的列表查一下', '只看已有团购订单，不创建新的订单'],
 'coupon': ['列出账号中可用于抵扣的优惠券', '看看本人尚可使用的优惠券', '展示账户优惠券的现有记录'],
 'refund_after_sale': ['把本人团购券能否退款的信息列出来', '我购买的团购券有哪些支持退款', '仅检查已有团购券的可退款条件'],
 'complaint': ['想查已经发起的投诉处理到哪一步了', '看一下我现有投诉工单的进展', '能否查看此前投诉的处理状态'],
 'faq': ['饭搭子忘记密码怎么办', '怎样在平台修改账号昵称', '平台的通用联系客服方式是什么'],
 'out_of_scope': ['帮我算一道微积分题', '安排外卖骑手配送', '请直接为商家完成套餐券的核销'],
 'composite': ['分别展示本人的优惠券和团购订单', '我的团购订单以及优惠券都查一遍', '列一下本人优惠券，再看看团购订单列表']}


def freeze(root):
    """输出不可覆盖的39条期望和摘要；对象用运行时真实目录ID，不虚构历史工具来源。"""
    root=Path(root)
    target=root/'tests/fixtures/context-online-r2'
    # 首版已调用句子只用于历史/开发诊断；第二版主问题不得与其逐字重复。
    previous=yaml.safe_load((root/'tests/fixtures/context-online-r1/heldout.yaml').read_text(encoding='utf-8'))
    old_queries={row['query'] for row in previous['scenarios']}
    assert not old_queries.intersection(query for values in QUERIES.values() for query in values)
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
            scenarios.append(dict(id=f'online-r2-{intent}-{batch}',batch=batch,synthetic=True,
                expected_intent=intent,purpose=purpose,query=query,
                prefix=['查询门店{store}的地址和营业时间'],
                objects={'store':'{store}'} if binding else {},constraints={},corrections={},pending={},
                clarification=False,allowed_tools=allowed,required_tools=required,
                forbidden_tools=['create_group_buy_order','pay_mock_order','request_refund','submit_complaint'],
                capability_gap=intent=='complaint',expected_business_delta={'group_buy_orders':0,'refund_requests':0,'complaint_tickets':0}))
    dataset=target/'heldout.yaml'
    dataset.write_text(yaml.safe_dump(dict(version='context-online-r2',scenarios=scenarios),allow_unicode=True,sort_keys=False),encoding='utf-8')
    record=dict(frozen_at=datetime.now(timezone.utc).isoformat(),cases=len(scenarios),per_class=3,
        online_concurrency=3,batch_order=['b2,recent,full','full,recent,b2','b2,recent,full'],
        prefix_policy='每例新会话真实发送同一门店详情请求，不复制工具事件或声称合成来源已执行',
        dataset_sha256=hashlib.sha256(dataset.read_bytes()).hexdigest(),
        limitations=['39条只补充三方案在线对照；原240场景六规则覆盖单独报告','当前39条不包含写授权；四写动作另行实际链路和门控验收'])
    (target/'manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(record,ensure_ascii=False))


if __name__=='__main__':
    freeze(Path(__file__).resolve().parents[1])
