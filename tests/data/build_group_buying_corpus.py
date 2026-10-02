"""离线展开 Task9 的团购审核候选整句，输出可逐条复核的 YAML 数据。

本模块不是运行时分类器。只组合明确的单目标文案和礼貌前缀，再经生产规范化器
校验冲突；应用运行时仍读取固定整句，不执行这里的生成逻辑。语料来源是合成文案，
需要主 Agent 和独立验收逐组语义复核，不能将生成本身称为人工审核或模型准确率。
"""

from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from intent.local_text_cleaner import normalize_for_exact_match


# 每个组合的对象与询问维度都属于同一意图；不插入真实门店、订单号或个人信息。
# 前缀仅生成固定配置条目，不能在请求时删除前缀或执行包含匹配。
PREFIXES = ("", "请", "帮我", "请帮我")
BASES = {
    "greeting": ["您好", "哈喽", "嗨", "早上好", "下午好", "晚上好", "你是什么助手", "介绍一下你自己", "你有什么能力", "你好呀"],
    "chitchat": ["陪我聊聊天", "讲个轻松的故事", "今天心情有点低落", "和我闲聊一会儿", "我有点无聊", "聊聊日常生活", "说个有趣的笑话", "分享一个小故事", "陪我说说话", "聊点开心的事情"],
    "store_recommendation": [
        f"推荐{condition}的{kind}门店"
        for condition in ("附近支持到店团购", "适合朋友聚餐", "适合双人约会", "人均百元以内", "评分较高", "距离较近")
        for kind in ("火锅", "烤肉", "川菜", "粤菜", "中餐")
    ],
    "deal_recommendation": [
        f"推荐{people}的{kind}团购套餐"
        for people in ("适合一人", "适合两人", "适合三人", "适合四人", "适合五人", "适合六人")
        for kind in ("火锅", "烤肉", "川菜", "粤菜", "中餐")
    ],
    "store_info": [
        f"查询{name}门店的{field}"
        for name in ("星河火锅", "星月烤肉", "青禾川菜", "云栖粤菜", "山海中餐")
        for field in ("营业时间", "详细地址", "联系电话", "停车设施", "包间设施", "人均消费")
    ],
    "review_query": [
        f"查询{name}{target}的{field}"
        for name in ("星河火锅", "星月烤肉", "青禾川菜", "云栖粤菜", "山海中餐")
        for target in ("门店", "团购套餐")
        for field in ("评价内容", "用户评分", "食客口碑")
    ],
    "group_buy_order": [
        f"{verb}我的{target}"
        for verb in ("查询", "查看", "展示", "列出", "检索")
        for target in ("团购订单", "待付款团购订单", "已支付团购订单", "团购券", "未使用团购券", "团购券有效期")
    ],
    "coupon": [
        f"{verb}我的优惠券{field}"
        for verb in ("查询", "查看", "展示", "列出", "检索")
        for field in ("列表", "有效期", "状态", "使用门槛", "适用套餐", "抵扣条件")
    ],
    "refund_after_sale": [
        f"{verb}我的团购{target}"
        for verb in ("查询", "查看", "展示", "列出", "检索")
        for target in ("退款申请", "退款申请状态", "退款申请进度", "待处理退款申请", "售后申请", "售后申请进度")
    ],
    "complaint": [
        f"我要投诉{target}{problem}"
        for target in ("团购门店", "平台客服", "团购商家", "门店工作人员", "团购平台")
        for problem in ("服务态度差", "不处理服务问题", "服务承诺不实", "拒绝处理反馈", "服务流程不规范", "服务说明与实际不符")
    ],
    "faq": [
        f"{topic}{ending}"
        for topic in ("团购购买流程", "团购券退款规则", "团购券使用规则", "团购评价资格", "账号修改流程", "平台客服联系方式")
        for ending in ("是什么", "如何了解", "请说明一下", "有哪些规定", "能解释一下吗")
    ],
}


def build() -> None:
    """保留原 27 条并展开候选，整句冲突或有损形态直接报错，写入固定 YAML。"""
    path = ROOT / "config/local_exact_intents.yaml"
    original = yaml.safe_load(path.read_text(encoding="utf-8"))
    # 读取原基线，确保扩充不是替换旧审核句；保持首批 27 条先后位置。
    intents = original["intents"]
    seen = {}
    for intent, phrases in intents.items():
        for phrase in phrases:
            seen[normalize_for_exact_match(phrase).normalized_query] = intent
    for intent, bases in BASES.items():
        prefixes = ("",) if intent in {"greeting", "chitchat"} else PREFIXES
        for base in bases:
            for prefix in prefixes:
                phrase = prefix + base
                cleaned = normalize_for_exact_match(phrase)
                if cleaned.lossy_cleanup:
                    raise ValueError(f"有损候选：{phrase}")
                key = cleaned.normalized_query
                if key in seen:
                    if seen[key] != intent:
                        raise ValueError(f"跨意图冲突：{phrase}")
                    continue
                seen[key] = intent
                intents[intent].append(phrase)
    # 生成元数据明确标识审查状态，不能用脚本生成冒充人工签字。
    original["version"] = "group-buying-local-exact-v3"
    header = (
        "# Task9 合成单目标整句候选；主 Agent 逐组检查，独立验收语义与规范化后才能交付。\n"
        "# 仅用于固定整句哈希查询；禁止把生成器、前缀组合或关键词匹配放入运行时。\n"
        "# 保留原 27 条；out_of_scope 不进入本地终结；有损清洗无条件进入模型。\n"
        "# 审查依据与实际数量见 docs/verification/2026-10-03-task9-development.md。\n"
    )
    path.write_text(header + yaml.safe_dump(original, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print({"total": len(seen), "counts": {key: len(value) for key, value in intents.items()}})


def expand_model_examples() -> None:
    """机械合并明确列出的新增示例；保留原提示词和阈值，防止混入评测文案。"""
    path = ROOT / "config/intent_templates.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    additions = yaml.safe_load((ROOT / "tests/data/group_buying_template_additions.yaml").read_text(encoding="utf-8"))
    for intent in payload["intents"]:
        for kind, field in (("positive", "positive_examples"), ("negative", "negative_examples"), ("boundary", "boundary_examples")):
            # 去重保留旧例，反例和边界句只进入模型提示词，不进入本地终结列表。
            intent[field] = list(dict.fromkeys(intent[field] + additions[intent["name"]][kind]))
    payload["version"] = "group-buying-intent-v2"
    header = (
        "# Task9 团购完整模板；每类 12 个正例、6 个反例、4 个边界例。\n"
        "# 背景 state、模型和 0.80 置信度 / 0.10 分差不变；示例扩充是独立实验变量。\n"
        "# 礼貌开场不是独立目标，业务任务优先；查券和退款同目标，多目标才进入 DAG。\n"
        "# 团购券是购买凭证，优惠券是抵扣权益；具体售后不同于平台通用规则。\n"
        "# 核销、ASR、真实退款到账、外卖配送和优惠券写操作仍不在本期能力范围。\n"
    )
    path.write_text(header + yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")


def build_shadow_cases() -> None:
    """另建 v3 影子集，保留历史 v2 不覆盖，显式记录新收录问候的预期变更。"""
    path = ROOT / "tests/data/group_buying_local_exact_shadow_cases.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["version"] = "group-buying-local-exact-shadow-v3"
    for case in payload["cases"]:
        if case["id"] == "near-short-greeting":
            case["expected_local_intent"] = "greeting"
            case["group"] = "new_exact_match"
    # 每类取明确候选的首尾，再加入否定、多目标、有损样例；不从实际分类结果推导预期。
    for intent, phrases in BASES.items():
        for index, query in enumerate((phrases[0], phrases[-1])):
            payload["cases"].append({"id": f"v3-{intent}-{index}", "group": "new_exact_match",
                                     "query": query, "expected_local_intent": intent})
        payload["cases"].append({"id": f"v3-{intent}-compound", "group": "composite",
                                 "query": phrases[0] + "，再查询我的优惠券", "expected_local_intent": None})
        payload["cases"].append({"id": f"v3-{intent}-negation", "group": "negation",
                                 "query": "不要" + phrases[0], "expected_local_intent": None})
    header = "# Task9 影子集 v3；历史 v2 不覆盖，仅你好呀预期从未收录改为整句 greeting。\n# 新增各类整句、否定与多目标样例，评测不访问网络或数据库。\n"
    (ROOT / "tests/data/group_buying_local_exact_shadow_v3.yaml").write_text(
        header + yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")


if __name__ == "__main__":
    build()
    expand_model_examples()
    build_shadow_cases()
