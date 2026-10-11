"""修复后的第三版在线合成语料冻结：每类三条首次在线句子，同一真实门店前缀。

此集补充真实服务意图/目的/工具/业务观测，不取代原240场景的六规则覆盖，也不
复用CC08的绑定准确率分母。冻结后不按实际模型输出修改期望，失败保留。
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import yaml


# 每批每类一条；只选择现有读取目的及明确能力缺口，没有授权任何四种业务写动作。
QUERIES = {'greeting': ['晚上好，饭搭子', '上午好呀，见到你了', '你好，第一次来这里'],
 'chitchat': ['说个轻松的趣味故事吧', '随便聊聊最近的心情', '我们聊点与点餐无关的小事'],
 'store_recommendation': ['推荐南京适合吃饭的门店', '请找几家苏州的餐厅', '武汉有哪些餐馆值得选'],
 'deal_recommendation': ['前面查过的那家店，团购套餐有哪些', '刚才的餐厅正在卖哪些套餐', '请展示上述门店的团购套餐目录'],
 'store_info': ['请查询刚才那家门店的具体营业时段', '之前那家店的详细地址是什么', '展示上面餐厅的营业信息'],
 'review_query': ['看一下前面门店的顾客评论', '刚查过的店，别人怎么评价的', '给我看看那家餐厅已有的公开评价'],
 'group_buy_order': ['查询账号下已存在的团购订单', '列出我的团购购买记录', '把我以前的团购订单找出来'],
 'coupon': ['查询我账户里的优惠券清单', '我有哪些仍有效的优惠券，帮我看一下', '把本人已有的优惠券记录显示出来'],
 'refund_after_sale': ['看看我持有团购券的退款资格', '查查本人团购券是否满足可退条件', '请读取我已购团购券的退款规则'],
 'complaint': ['查询之前提交的投诉当前处理进度', '请看本人投诉现在处理到什么状态', '想了解已提交投诉的最新进展'],
 'faq': ['平台修改登录密码的步骤是什么', '怎样找回饭搭子的登录密码', '饭搭子客服通常怎么联系'],
 'out_of_scope': ['请帮我预订一家酒店客房', '把订单交给骑手送到家', '替商家核销这张团购券'],
 'composite': ['请同时查我的团购订单和账户优惠券', '帮我列出优惠券记录，并查询已购团购订单', '先看我有哪些团购订单，再列本人优惠券']}


def freeze(root):
    """输出不可覆盖的39条期望和摘要；对象用运行时真实目录ID，不虚构历史工具来源。"""
    root=Path(root)
    target=root/'tests/fixtures/context-online-r3'
    # 前两版已调用句子只用于历史/开发诊断；第三版主问题不得与其逐字重复。
    old_queries=set()
    for version in (1,2):
        previous=yaml.safe_load((root/f'tests/fixtures/context-online-r{version}/heldout.yaml').read_text(encoding='utf-8'))
        old_queries.update(row['query'] for row in previous['scenarios'])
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
            scenarios.append(dict(id=f'online-r3-{intent}-{batch}',batch=batch,synthetic=True,
                expected_intent=intent,purpose=purpose,query=query,
                prefix=['查询门店{store}的地址和营业时间'],
                objects={'store':'{store}'} if binding else {},constraints={},corrections={},pending={},
                clarification=False,allowed_tools=allowed,required_tools=required,
                forbidden_tools=['create_group_buy_order','pay_mock_order','request_refund','submit_complaint'],
                capability_gap=intent=='complaint',expected_business_delta={'group_buy_orders':0,'refund_requests':0,'complaint_tickets':0}))
    dataset=target/'heldout.yaml'
    dataset.write_text(yaml.safe_dump(dict(version='context-online-r3',scenarios=scenarios),allow_unicode=True,sort_keys=False),encoding='utf-8')
    record=dict(frozen_at=datetime.now(timezone.utc).isoformat(),cases=len(scenarios),per_class=3,
        online_concurrency=3,batch_order=['b2,recent,full','full,recent,b2','b2,recent,full'],
        prefix_policy='每例新会话真实发送同一门店详情请求，不复制工具事件或声称合成来源已执行',
        dataset_sha256=hashlib.sha256(dataset.read_bytes()).hexdigest(),
        limitations=['39条只补充三方案在线对照；原240场景六规则覆盖单独报告','当前39条不包含写授权；四写动作另行实际链路和门控验收'])
    (target/'manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(record,ensure_ascii=False))


if __name__=='__main__':
    freeze(Path(__file__).resolve().parents[1])
