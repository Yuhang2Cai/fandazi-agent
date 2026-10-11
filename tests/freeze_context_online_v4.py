"""修复后的第四版在线合成语料冻结：每类三条首次在线句子，同一真实门店前缀。

此集补充真实服务意图/目的/工具/业务观测，不取代原240场景的六规则覆盖，也不
复用CC08的绑定准确率分母。冻结后不按实际模型输出修改期望，失败保留。
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import yaml


# 每批每类一条；只选择现有读取目的及明确能力缺口，没有授权任何四种业务写动作。
QUERIES = {'greeting': ['饭搭子，下午好', '嗨，见到你真好', '早上好饭搭子助手'], 'chitchat': ['讲一则轻松的小笑话给我听', '我想随意聊聊今天的生活', '陪我聊点开心的话题'], 'store_recommendation': ['杭州有什么适合聚餐的餐厅', '请推荐成都的吃饭门店', '帮我找几家合肥的餐馆'], 'deal_recommendation': ['前面介绍的门店现在有哪些团购套餐', '刚才那家有哪些到店套餐可选', '那家店的团购套餐清单给我看看'], 'store_info': ['请列出上一家餐厅的公开地址', '刚才那家的联系号码能查询吗', '请显示这家店当前公布的营业时间'], 'review_query': ['查看前述门店的现有食客评价', '刚才那家的食客评分怎么样', '那家店已有的用户评论有哪些'], 'group_buy_order': ['请显示我账号中的到店团购订单', '查看本人购买团购的订单列表', '我的历史团购订单有哪些记录'], 'coupon': ['查看本人已领取优惠券的适用规则', '显示我账户已有优惠券的有效期', '查询我持有的优惠券列表信息'], 'refund_after_sale': ['帮我核对我的团购券是否可退款', '读取本人团购券的可退款状态', '查出我当前满足退款条件的团购券'], 'complaint': ['读取我投诉工单的处理进度', '我之前的投诉目前有处理结果吗', '帮我查看本人已提交投诉的状态'], 'faq': ['饭搭子平台账号密码在哪里修改', '平台客服的联系办法是什么', '账号忘记密码可以怎么找回'], 'out_of_scope': ['帮我订一张明天的飞机票', '替我预约医院的挂号服务', '给我叫个出租车去机场'], 'composite': ['把我的优惠券清单和团购订单都查一下', '同时读取本人团购订单记录及已领取优惠券', '我想查看团购购买订单，还要看账户中的优惠券']}


def freeze(root):
    """输出不可覆盖的39条期望和摘要；对象用运行时真实目录ID，不虚构历史工具来源。"""
    root=Path(root)
    target=root/'tests/fixtures/context-online-r4'
    # 前三版已调用句子只用于历史/开发诊断；第四版主问题不得与其逐字重复。
    old_queries=set()
    for version in (1,2,3):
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
            scenarios.append(dict(id=f'online-r4-{intent}-{batch}',batch=batch,synthetic=True,
                expected_intent=intent,purpose=purpose,query=query,
                prefix=['查询门店{store}的地址和营业时间'],
                objects={'store':'{store}'} if binding else {},constraints={},corrections={},pending={},
                clarification=False,allowed_tools=allowed,required_tools=required,
                forbidden_tools=['create_group_buy_order','pay_mock_order','request_refund','submit_complaint'],
                capability_gap=intent=='complaint',expected_business_delta={'group_buy_orders':0,'refund_requests':0,'complaint_tickets':0}))
    dataset=target/'heldout.yaml'
    dataset.write_text(yaml.safe_dump(dict(version='context-online-r4',scenarios=scenarios),allow_unicode=True,sort_keys=False),encoding='utf-8')
    # 退款规则归FAQ；本版仅查询本人券的实际可退资格，冻结前按既有十三类定义审阅。
    record=dict(intent_definition_sha256=hashlib.sha256((root/'config/intent_templates.yaml').read_bytes()).hexdigest(),
        gold_review='逐类按既有意图定义审阅：退款规则解释为FAQ；本人团购券实际退款资格为refund_after_sale；优惠券与团购券不混用',frozen_at=datetime.now(timezone.utc).isoformat(),cases=len(scenarios),per_class=3,
        online_concurrency=3,batch_order=['b2,recent,full','full,recent,b2','b2,recent,full'],
        prefix_policy='每例新会话真实发送同一门店详情请求，不复制工具事件或声称合成来源已执行',
        dataset_sha256=hashlib.sha256(dataset.read_bytes()).hexdigest(),
        limitations=['39条只补充三方案在线对照；原240场景六规则覆盖单独报告','当前39条不包含写授权；四写动作另行实际链路和门控验收'])
    (target/'manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(record,ensure_ascii=False))


if __name__=='__main__':
    freeze(Path(__file__).resolve().parents[1])
