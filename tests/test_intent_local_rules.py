import pytest

from intent.local_rules import LocalRuleClassifier


@pytest.mark.parametrize("query", ["你好", "您好呀", "你是谁？", "介绍一下你自己"])
def test_pure_greeting_is_handled_locally(query):
    result = LocalRuleClassifier().classify(query)

    assert result is not None
    assert result.intent == "greeting"
    assert result.confidence == 1.0
    assert result.scores == {"greeting": 1.0}


@pytest.mark.parametrize(
    "query",
    [
        "你好，推荐附近的川菜馆",
        "您好，我的订单到哪了",
        "你能帮我申请退款吗",
    ],
)
def test_business_request_is_not_intercepted(query):
    assert LocalRuleClassifier().classify(query) is None


def test_unrelated_chat_is_not_intercepted():
    assert LocalRuleClassifier().classify("今天心情不太好") is None


@pytest.mark.parametrize("query", ["  HELLO  ", "嗨！", "你是谁呀。"])
def test_rule_normalizes_case_and_punctuation(query):
    result = LocalRuleClassifier().classify(query)

    assert result is not None
    assert result.intent == "greeting"
