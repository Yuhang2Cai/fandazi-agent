import pytest

from intent.local_rules import LocalRuleClassifier


@pytest.mark.parametrize("query", ["你好请问", "HELLO请问！", "推荐附近的西餐厅"])
def test_audited_exact_phrase_is_handled_locally(query):
    """人工审核过的整句文案才可以由第一层直接终结。"""
    result = LocalRuleClassifier().classify(query)

    assert result is not None
    assert result.intent in {"greeting", "restaurant_recommendation"}
    assert result.confidence == 1.0
    assert result.scores == {result.intent: 1.0}
    assert result.rule_version == "local-exact-v1"
    assert result.normalized_query
    assert result.lossy_cleanup is False


def test_unreviewed_greeting_is_not_intercepted():
    """未进入人工审核清单的问候表达不能因为包含问候词而被猜测为 greeting。"""
    classifier = LocalRuleClassifier()

    assert classifier.classify("你好") is None
    assert classifier.last_failure_reason == "exact_rule_miss"


@pytest.mark.parametrize(
    "query",
    [
        "你好，推荐附近的川菜馆",
        "您好，我的订单到哪了",
        "你能帮我申请退款吗",
    ],
)
def test_business_request_is_not_intercepted(query):
    classifier = LocalRuleClassifier()

    assert classifier.classify(query) is None
    assert classifier.last_failure_reason == "exact_rule_miss"


def test_unrelated_chat_is_not_intercepted():
    classifier = LocalRuleClassifier()

    assert classifier.classify("今天心情不太好") is None
    assert classifier.last_failure_reason == "exact_rule_miss"


@pytest.mark.parametrize("query", ["  HELLO请问  ", "你好请问！"])
def test_rule_normalizes_case_and_punctuation(query):
    """只允许清洗展示噪声，不能借助同义替换扩大规则覆盖范围。"""
    result = LocalRuleClassifier().classify(query)

    assert result is not None
    assert result.intent == "greeting"


def test_lossy_cleanup_skips_local_matching():
    """输入包含 URL 等可能承载业务参数的内容时，必须交给第二层。"""
    classifier = LocalRuleClassifier()

    assert classifier.classify("你好请问 https://example.com") is None
    assert classifier.last_failure_reason == "lossy_cleanup"


def test_unavailable_rule_file_disables_local_classifier(tmp_path):
    """规则文件加载失败时只禁用第一层，不能用部分配置继续分类。"""
    classifier = LocalRuleClassifier(template_path=tmp_path / "missing.yaml")

    assert classifier.classify("你好请问") is None
    assert classifier.last_failure_reason == "local_rule_unavailable"
