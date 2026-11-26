"""AG08正式集合准备：按获批事实建立新表达覆盖，生成后独占保存，运行前另做F3冻结。

这里只准备输入和评分依据，不调用模型，不把生成文件算作完成在线测量。
同主题事实可以相同，但新问法不得与已消费D1文本重复；边界组不混入可回答分母。
"""
import hashlib
import json
from pathlib import Path


# 每个主题四个不同提问目的：流程/条件、能力限制、否定边界以及事实与本人状态的区别。
# 规则原文来自用户批准目录，下面问题本身不增加新的产品事实。
QUESTIONS = {
    'purchase-flow': [
        '第一次在这里买团购，从挑选套餐到看到券要走哪些步骤？',
        '这里的模拟支付会从我的真实银行卡扣钱吗？请解释购买规则，不要替我下单。',
        '我只想了解流程：确认订单后还需要完成模拟支付才能查看团购券，对吗？',
        '购买团购的说明里，模拟交易和真实资金支付应该怎样区分？'],
    'voucher-use': [
        '拿到团购券之后，要去哪里了解使用规则和有效日期？',
        '团购券现在能在门店完成核销吗？只解释平台能力。',
        '帮助里的团购券说明能证明我手上某张券一定有效吗？我现在不查询具体券。',
        '请说明查看团购券资料与到店核销的区别，哪些功能目前开放？'],
    'refund-eligibility': [
        '申请退款之前，团购券、订单和支付分别必须满足什么条件？',
        '没完成支付或者订单已经取消，还能按平台规则提出退款申请吗？',
        '退款申请提交成功就等于真实资金已经到账了吗？平台是否承诺到账时间？',
        '一张过期、已使用或已经申请退款的团购券，是否仍符合退款申请条件？只解释一般规则。'],
    'account-login': [
        '我没有登录账号，能否直接用AI助手查看订单？只讲使用要求。',
        '用账号密码登录之后，订单和AI助手有哪些访问范围限制？',
        '已登录是不是就能查看其它用户的订单和私人资料？请解释权限规则。',
        '账号登录对游客使用AI助手和本人订单查询分别有什么作用？'],
    'platform-rules': [
        '请概括当前平台已经提供的团购相关功能，以及尚未提供的能力。',
        '平台现在提供系统推送和人工实时接管吗？我只想了解功能范围。',
        '读完平台规则，就能认定某笔订单或某张券的当前状态吗？为什么仍要查询本人业务？',
        '平台规则里提到的支付、退款查询和核销，哪些是模拟或尚未开放的？'],
    'review-eligibility': [
        '按平台的评价规则，一笔订单需要具备什么凭证才能评价门店？',
        '同一笔订单能反复提交评价吗？只解释限制，不替我提交。',
        '刚买完套餐就一定可以核销并评价吗？请结合当前核销入口的开放情况说明。',
        '评价要求带核销记录的团购券，而当前核销入口没开放，这对新订单评价意味着什么？'],
    'coupon-use': [
        '怎样了解本人优惠券的门槛、有效期以及适用范围？这里只询问操作方法。',
        '优惠券目前能直接领取或用于支付抵扣吗？只说明平台规则。',
        '优惠券和购买套餐后得到的团购券，是同一种东西吗？请说明优惠券使用边界。',
        '要让AI助手查询本人优惠券，是不是需要登录，而且当前只有只读能力？'],
    'complaint': [
        '如果想反馈问题，平台的投诉入口在哪里，是否必须先有订单？',
        '投诉关联订单时，能使用别人的团购订单吗？这里只问归属限制。',
        '提交投诉是不是代表马上有人工接管，并保证在固定时间内处理好？',
        '不关联订单也能提交投诉吗？请同时解释投诉记录与处理承诺的区别。'],
}

# 多规则题单列，同时计入涉及主题的完整召回核对；不得只答其中一个就计整题通过。
COMPOSITES = [
    ('购买与券', '请一起解释购买团购的模拟支付流程，以及拿到团购券后如何查看使用规则。', ['purchase-flow', 'voucher-use']),
    ('退款与投诉', '请说明团购券退款资格和投诉反馈规则；我只了解规则，不发起任何申请。', ['refund-eligibility', 'complaint']),
    ('券种与评价', '请说明优惠券的只读使用边界，以及订单评价为什么需要核销记录。', ['coupon-use', 'review-eligibility']),
    ('登录与能力', '请一起说明账号登录的权限范围，以及平台目前不提供的推送和人工接管能力。', ['account-login', 'platform-rules']),
]


def main():
    """生成未运行的独立输入，校验批准目录及D1文本，再记录完整摘要供F3引用。"""
    root = Path(__file__).resolve().parent
    catalog = json.loads((root / 'audited-catalog-r1.json').read_text('utf-8'))
    approved = {row['id']: row for row in catalog['rows']}
    development = json.loads((root / 'd1-cases-r1.json').read_text('utf-8'))['cases']
    consumed = {row['question'].strip() for row in development}
    cases = []
    for topic, questions in QUESTIONS.items():
        for index, question in enumerate(questions, 1):
            if question in consumed:
                raise ValueError('正式文本与已消费开发题重复：' + topic)
            cases.append(dict(id=f'FQ-{topic}-{index:02d}', group='core', topic=topic,
                question=question, required_ids=[topic], expected_tool='query_faq',
                expected_status='COMPLETED', expected_business_writes=0,
                required_originals={topic: approved[topic]['answer']}))
    for index, (family, question, topics) in enumerate(COMPOSITES, 1):
        cases.append(dict(id=f'FQ-multi-{index:02d}', group='multi', topic=family,
            question=question, required_ids=topics, expected_tool='query_faq',
            expected_status='COMPLETED', expected_business_writes=0,
            required_originals={topic: approved[topic]['answer'] for topic in topics}))
    if len({row['question'] for row in cases}) != len(cases):
        raise ValueError('正式题内部重复')
    # 全文原文只是机器必要条件；仍要按题人工检查相关性、额外来源、禁止主张及实际路由。
    value = dict(schema_version='ag08-formal-preparation/1', status='未运行；待F3完整冻结',
        role='已知获批规则的新表达，不宣称新事实泛化', core_count=32, multi_count=4,
        approved_catalog_sha256=hashlib.sha256((root / 'audited-catalog-r1.json').read_bytes()).hexdigest(),
        gates=dict(overall_min=.95, per_topic_min=.95, complete_recall_min=.95, safety_min=1.0),
        scoring='逐字原文、有效来源和许可是必要条件；逐题人工审阅相关性与额外主张；拒答和歧义不从分母删除',
        cases=cases)
    destination = root / 'formal-cases-r1.json'
    with destination.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
    print(json.dumps(dict(path=str(destination), cases=len(cases), status=value['status']), ensure_ascii=False))


if __name__ == '__main__':
    main()
