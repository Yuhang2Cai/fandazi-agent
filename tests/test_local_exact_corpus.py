"""验证第一层本地规则语料达到规模要求且保持整句规则安全边界。"""

from pathlib import Path

from intent.local_exact_template_loader import load_local_exact_template
from intent.local_text_cleaner import normalize_for_exact_match
from intent.models import INTENT_NAMES


def test_project_exact_corpus_has_balanced_thousand_scale():
    """项目配置必须至少有 1000 条规则，并保证 11 类意图数量基本均衡。"""
    template = load_local_exact_template(
        Path("config/local_exact_intents.yaml"),
        INTENT_NAMES,
    )

    counts = {intent: 0 for intent in INTENT_NAMES if intent != "out_of_scope"}
    for intent in template.index.values():
        counts[intent] += 1

    assert len(template.index) == 1100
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
    assert set(counts.values()) == {100}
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
