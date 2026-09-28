"""验证第一层本地规则语料达到规模要求且保持整句规则安全边界。"""

from pathlib import Path

import yaml

from intent.local_exact_template_loader import load_local_exact_template
from intent.local_text_cleaner import normalize_for_exact_match
from intent.models import INTENT_NAMES


def test_project_exact_corpus_has_balanced_1760_rules():
    """项目配置必须包含 1760 条规则，并保证 11 类意图各有 160 条。"""
    template = load_local_exact_template(
        Path("config/local_exact_intents.yaml"),
        INTENT_NAMES,
    )

    counts = {intent: 0 for intent in INTENT_NAMES if intent != "out_of_scope"}
    for intent in template.index.values():
        counts[intent] += 1

    assert len(template.index) == 1760
    assert set(counts) == {
        "greeting",
        "chitchat",
        "restaurant_recommendation",
        "dish_recommendation",
        "restaurant_info",
        "review_query",
        "order",
        "coupon",
        "refund_after_sale",
        "complaint",
        "faq",
    }
    assert set(counts.values()) == {160}
    assert "out_of_scope" not in template.index.values()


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


def test_polite_prefix_rules_have_non_polite_counterparts():
    """以请或帮我开头的文案必须同时拥有去掉礼貌前缀的独立规则。"""
    template = load_local_exact_template(
        Path("config/local_exact_intents.yaml"),
        INTENT_NAMES,
    )

    raw_text = Path("config/local_exact_intents.yaml").read_text(encoding="utf-8")
    payload = yaml.safe_load(raw_text)
    for intent, phrases in payload["intents"].items():
        for phrase in phrases:
            if not phrase.startswith(("请", "帮我")):
                continue
            counterpart = phrase
            if counterpart.startswith("请"):
                counterpart = counterpart[1:]
            if counterpart.startswith("帮我"):
                counterpart = counterpart[2:]
            normalized = normalize_for_exact_match(counterpart).normalized_query
            assert normalized in template.index, (intent, phrase, counterpart)
