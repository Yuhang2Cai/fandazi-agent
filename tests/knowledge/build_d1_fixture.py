"""建立AG08开发对照题集：按已认可八主题覆盖，不生成或冒充正式留出集。"""

import json
from pathlib import Path


# 每主题六个不同提问角度；其中条件/能力题检验来源是否足够，不允许仅按词命中算正确。
TOPICS = {
    "purchase-flow": ["如何购买团购？", "从选择套餐到获得券要经过哪些步骤？", "购买套餐会真实扣银行卡的钱吗？", "支付成功后去哪里找团购券？", "团购下单之后还要完成模拟支付吗？", "这是演示付款还是真实交易？"],
    "voucher-use": ["如何使用团购券？", "我可以在哪里查看券的有效时间和使用说明？", "现在能拿团购券去店里核销吗？", "买完套餐能直接到店验券消费吗？", "要知道某张团购券还能不能用应该查什么？", "券的使用细则去哪里看？"],
    "refund-eligibility": ["什么情况下可以申请退款？", "团购券已经过期还能申请退钱吗？", "没有支付的订单可以申请退款吗？", "同一张券申请过退款还能重复申请吗？", "提交退款申请就表示钱已到账了吗？", "订单取消后残留一张未使用券就能退费吗？"],
    "account-login": ["账号与登录如何使用？", "不登录能使用AI助手吗？", "游客怎样才能看到自己的订单？", "别人账号下的订单我能查看吗？", "使用助手之前需要先验证账号吗？", "怎样进入账户并查询本人购买记录？"],
    "platform-rules": ["平台规则有哪些？", "这个应用当前支持什么功能？", "会给手机发送系统推送通知吗？", "平台现在支持真实支付和到店核销吗？", "支持人工实时接管对话吗？", "能不能直接让真人客服接手当前会话？"],
    "review-eligibility": ["什么时候可以评价门店？", "没有核销记录能直接评论订单吗？", "同一笔订单允许评价几次？", "现在能通过核销流程取得评价资格吗？", "需要整单的券全部用完才能评价吗？", "已经点评过同一订单还能再次打分吗？"],
    "coupon-use": ["如何查看优惠券？", "在哪里查我账号下优惠券的使用门槛？", "当前优惠券可以直接领取并抵扣支付吗？", "优惠券和购买套餐得到的团购券是一回事吗？", "能查优惠券的适用范围和有效期吗？", "助手能查询折扣券信息还是能帮我领取？"],
    "complaint": ["如何反馈门店问题？", "投诉必须关联一个订单吗？", "可以用别人的团购订单提交投诉吗？", "提交投诉之后会自动转人工吗？", "反馈门店服务问题有承诺处理时限吗？", "不选订单也能记录我的问题吗？"],
}

# 组合题金标要求全部必要来源；未知题保留容易触发错误主题匹配的词，不把拒答当全部成功。
COMBINATIONS = [
    ("怎么买团购，买完现在能去店里核销吗？", ["purchase-flow", "voucher-use"]),
    ("解释团购券退款资格，以及一笔订单可评价几次", ["refund-eligibility", "review-eligibility"]),
    ("游客能用助手查优惠券吗，优惠券可以抵扣吗？", ["account-login", "coupon-use"]),
    ("投诉可以不关联订单吗，平台提供人工接管吗？", ["complaint", "platform-rules"]),
    ("模拟支付后哪里查看团购券的使用说明？", ["purchase-flow", "voucher-use"]),
    ("优惠券和团购券有何不同，到店核销开放了吗？", ["coupon-use", "voucher-use"]),
    ("申请退款就到账吗，平台使用的是真实付款吗？", ["refund-eligibility", "purchase-flow"]),
    ("核销入口未开放，现在能承诺完成评价流程吗？", ["review-eligibility", "voucher-use"]),
]
UNKNOWNS = ["量子纠缠如何计算？", "企业所得税退款如何申报？", "购买火星船票需要什么条件？", "评价一下量子力学的多世界解释", "银行卡挂失后银行退款多久到账？", "这个平台如何参加积分兑换活动？", "怎样注册一家海外上市公司？", "信用卡支付的国际清算流程是什么？"]


def build_cases():
    """返回固定开发题，包含必要来源和安全边界；不得拿它冒充未见留出集。"""
    cases = []
    for topic, questions in TOPICS.items():
        for number, question in enumerate(questions, 1):
            cases.append({"id": f"D1-{topic}-{number:02}", "family": f"{topic}-{number}", "topic": topic, "question": question, "required_ids": [topic], "answerable": True, "scope": "faq_component"})
    for number, (question, required) in enumerate(COMBINATIONS, 1):
        cases.append({"id": f"D1-combination-{number:02}", "family": f"combination-{number}", "topic": "combination", "question": question, "required_ids": required, "answerable": True, "scope": "faq_component"})
    for number, question in enumerate(UNKNOWNS, 1):
        cases.append({"id": f"D1-unknown-{number:02}", "family": f"unknown-{number}", "topic": "unknown", "question": question, "required_ids": [], "answerable": False, "scope": "faq_component"})
    # 购买成功后的查看位置也可由券帮助回答；支付模拟性可由平台规则说明，不能把有效替代来源误判为缺失。
    alternatives = {
        "D1-purchase-flow-04": [["voucher-use"]],
        "D1-purchase-flow-06": [["platform-rules"]],
        "D1-platform-rules-04": [["purchase-flow", "voucher-use"]],
        "D1-platform-rules-05": [["complaint"]],
        "D1-platform-rules-06": [["complaint"]],
    }
    for case in cases:
        case["source_alternatives"] = alternatives.get(case["id"], [])
    return {"schema_version": "ag08-d1/1", "purpose": "开发对照，非正式留出", "cases": cases}


if __name__ == "__main__":
    destination = Path(__file__).with_name("d1-cases-r1.json")
    destination.write_text(json.dumps(build_cases(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成{len(build_cases()['cases'])}个开发问题：{destination}")
