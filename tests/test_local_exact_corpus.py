"""验证 Task9 千级团购整句语料及其安全边界，并保护 Task3 原审核清单。

旧完整餐饮语料在非激活基线目录保存，本测试只消费当前团购配置，不混用历史命中率。
"""

from pathlib import Path

import yaml

from intent.local_exact_template_loader import load_local_exact_template
from intent.local_text_cleaner import normalize_for_exact_match
from intent.models import INTENT_NAMES


# 原版 25 条逐句审核清单独立保留；补充短问候不能通过替换原句来维持表面上的规模。
ORIGINAL_REVIEWED_PHRASES = {
    "你好请问": "greeting", "hello请问": "greeting", "你是谁": "greeting",
    "随便聊聊": "chitchat", "给我讲个笑话": "chitchat",
    "推荐附近适合到店用餐的门店": "store_recommendation",
    "寻找附近适合聚餐的团购门店": "store_recommendation",
    "推荐双人火锅团购套餐": "deal_recommendation", "推荐百元以内的团购套餐": "deal_recommendation",
    "查询星河火锅门店的营业时间": "store_info", "查询星河火锅门店的地址": "store_info",
    "查询星河火锅门店的评价": "review_query", "查询星河火锅团购套餐的评价": "review_query",
    "查询我的团购订单": "group_buy_order", "查询我的团购券": "group_buy_order",
    "查询我的团购券有效期": "group_buy_order", "查询我的优惠券": "coupon",
    "查看我的优惠券有效期": "coupon", "申请团购券退款": "refund_after_sale",
    "查询我的团购退款申请进度": "refund_after_sale", "查询我的团购售后申请": "refund_after_sale",
    "我要投诉团购门店的服务": "complaint", "我要投诉平台客服": "complaint",
    "团购套餐的购买流程是什么": "faq", "团购券的退款规则是什么": "faq",
}


def test_project_exact_corpus_has_thousand_group_buying_rules():
    """当前 1120 条覆盖 11 个可终结标签，不把旧餐饮基线计入团购规模。"""
    template = load_local_exact_template(
        Path("config/local_exact_intents.yaml"),
        INTENT_NAMES,
    )

    # 首版十三类不新增 composite 本地规则，原审核语料及生产审批状态保持不变。
    counts = {intent: 0 for intent in INTENT_NAMES if intent not in {"out_of_scope", "composite"}}
    for intent in template.index.values():
        counts[intent] += 1

    # 只统计当前可激活索引，避免基线文件的规模被算作此次团购交付。
    assert len(template.index) == 1120
    assert set(counts) == {
        "greeting",
        "chitchat",
        "store_recommendation",
        "deal_recommendation",
        "store_info",
        "review_query",
        "group_buy_order",
        "coupon",
        "refund_after_sale",
        "complaint",
        "faq",
    }
    assert all(count >= 2 for count in counts.values())
    assert "out_of_scope" not in template.index.values()
    assert "composite" not in template.index.values()


def test_short_greeting_extension_preserves_all_twenty_five_original_phrases():
    """扩充必须保留原版 25 条和两个明确问候，不用替换旧句虚增规模。"""
    template = load_local_exact_template(Path("config/local_exact_intents.yaml"), INTENT_NAMES)

    # 原清单是独立预期；允许新增，但删除或改标任何既有句都必须失败。
    expected = {**ORIGINAL_REVIEWED_PHRASES, "你好": "greeting", "hello": "greeting"}
    assert all(template.index.get(phrase) == intent for phrase, intent in expected.items())


def test_project_exact_corpus_contains_no_lossy_rule_shapes():
    """规则文案不能包含 URL、HTML、正文特殊符号或其他有损清洗形态。"""
    raw_text = Path("config/local_exact_intents.yaml").read_text(encoding="utf-8")

    assert "http://" not in raw_text
    assert "https://" not in raw_text
    assert "<script" not in raw_text.lower()
    assert "<a " not in raw_text.lower()
    assert "${" not in raw_text


def test_compound_and_negative_queries_do_not_hit_exact_rules():
    """业务追加、否定和多任务表达不能因为包含短语而被第一层终结。"""
    template = load_local_exact_template(
        Path("config/local_exact_intents.yaml"),
        INTENT_NAMES,
    )

    for query in ("你好，推荐一家餐厅", "我不想退款", "查询订单并申请退款"):
        normalized = normalize_for_exact_match(query).normalized_query
        assert normalized not in template.index


def test_every_reviewed_phrase_keeps_its_intent_after_normalization():
    """逐句验证规范化后的标签一致性，不推导新前缀变体来扩大第一层覆盖范围。"""
    template = load_local_exact_template(
        Path("config/local_exact_intents.yaml"),
        INTENT_NAMES,
    )

    raw_text = Path("config/local_exact_intents.yaml").read_text(encoding="utf-8")
    payload = yaml.safe_load(raw_text)
    # 完整遍历已审核清单，检查加载器没有丢条或在规范化时跨意图覆盖。
    for intent, phrases in payload["intents"].items():
        for phrase in phrases:
            normalized = normalize_for_exact_match(phrase).normalized_query
            assert template.index[normalized] == intent, (intent, phrase)
