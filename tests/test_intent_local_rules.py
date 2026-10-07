"""验证千级团购审核规则只做整句查询，未审核与有损输入继续交给模型。"""

import pytest

from intent.local_rules import LocalRuleClassifier


@pytest.mark.parametrize("query", [
    "你好请问", "HELLO请问！", "推荐附近适合到店用餐的门店",
    "你好", "hello", "你好！", "  HELLO!!!  ", "您好", "你好呀",
])
def test_audited_exact_phrase_is_handled_locally(query):
    """人工审核过的整句文案才可以由第一层直接终结。"""
    result = LocalRuleClassifier().classify(query)

    assert result is not None
    assert result.intent in {"greeting", "store_recommendation"}
    assert result.confidence == 1.0
    assert result.scores == {result.intent: 1.0}
    assert result.rule_version == "group-buying-local-exact-v3"
    assert result.normalized_query
    assert result.lossy_cleanup is False


@pytest.mark.parametrize("query", ["您好呀朋友", "你好呀朋友", "hello there"])
def test_unreviewed_greeting_is_not_intercepted(query):
    """Task9 已收录您好和你好呀，但追加正文仍不能按子串命中短问候。"""
    classifier = LocalRuleClassifier()

    assert classifier.classify(query) is None
    assert classifier.last_failure_reason == "exact_rule_miss"


@pytest.mark.parametrize(
    "query",
    [
        "你好，推荐附近的川菜馆",
        "你好，申请团购券退款",
        "hello，查询我的团购订单",
        "您好，我的订单到哪了",
        "你能帮我申请退款吗",
    ],
)
def test_business_request_is_not_intercepted(query):
    """包含熟悉业务词仍不代表审核整句，不能用子串终结未审核请求。"""
    classifier = LocalRuleClassifier()

    assert classifier.classify(query) is None
    assert classifier.last_failure_reason == "exact_rule_miss"


def test_unrelated_chat_is_not_intercepted():
    """闲聊同样必须逐句审核，防止第一层宽泛拦截所有心情类表达。"""
    classifier = LocalRuleClassifier()

    assert classifier.classify("今天心情不太好") is None
    assert classifier.last_failure_reason == "exact_rule_miss"


@pytest.mark.parametrize("query", ["  HELLO请问  ", "你好请问！"])
def test_rule_normalizes_case_and_punctuation(query):
    """只允许清洗展示噪声，不能借助同义替换扩大规则覆盖范围。"""
    result = LocalRuleClassifier().classify(query)

    assert result is not None
    assert result.intent == "greeting"


@pytest.mark.parametrize("query", [
    "你好请问 https://example.com", "你好 https://example.invalid", "hello https://example.invalid",
])
def test_lossy_cleanup_skips_local_matching(query):
    """输入包含 URL 等可能承载业务参数的内容时，必须交给第二层。"""
    classifier = LocalRuleClassifier()

    assert classifier.classify(query) is None
    assert classifier.last_failure_reason == "lossy_cleanup"


def test_unavailable_rule_file_disables_local_classifier(tmp_path):
    """规则文件加载失败时只禁用第一层，不能用部分配置继续分类。"""
    classifier = LocalRuleClassifier(template_path=tmp_path / "missing.yaml")

    assert classifier.classify("你好请问") is None
    assert classifier.last_failure_reason == "local_rule_unavailable"
