"""验证第一层精准规则使用的文本清洗边界和安全降级行为。"""

import pytest

from intent.local_text_cleaner import CleaningResult, normalize_for_exact_match


@pytest.mark.parametrize(
    ("query", "expected", "required_events"),
    [
        (
            " ＨＥＬＬＯ！！！ ",
            "hello",
            {"normalized_nfkc", "lowercased_ascii", "collapsed_punctuation"},
        ),
        (
            "你好\n\t  ",
            "你好",
            {"removed_control_whitespace", "collapsed_whitespace"},
        ),
        (
            "<b>你好</b>😊",
            "你好",
            {"stripped_safe_html", "removed_emoji"},
        ),
        (
            "~~~你好***",
            "你好",
            {"removed_edge_decorations"},
        ),
    ],
)
def test_safe_display_noise_is_removed_without_lossy_cleanup(
    query: str,
    expected: str,
    required_events: set[str],
):
    """安全展示噪声应被清除，并保留整句精确匹配所需的语义文本。"""
    result = normalize_for_exact_match(query)

    assert result.normalized_query == expected
    assert result.lossy_cleanup is False
    assert required_events.issubset(result.cleaning_events)


def test_cleaning_events_are_unique_and_stable():
    """同一清洗动作每次只记录一次，避免审计统计被重复事件污染。"""
    result = normalize_for_exact_match("  你好！！！  ")

    assert len(result.cleaning_events) == len(set(result.cleaning_events))


@pytest.mark.parametrize(
    "query",
    [
        "你好 https://example.com/store?id=1",
        "你好 www.example.com",
        "你好 <a href='https://example.com'>餐厅</a>",
        "你好 <script>alert(1)</script>",
        "你好 <b class='important'>餐厅</b>",
        "你好 <b>餐厅",
        "订单*123*",
        "金额~100~元",
        "你好 http://",
    ],
)
def test_business_bearing_or_ambiguous_noise_skips_exact_matching(query: str):
    """合法 URL、危险 HTML、正文符号和不确定 URL 不能被清洗后误命中。"""
    result = normalize_for_exact_match(query)

    assert result.lossy_cleanup is True


@pytest.mark.parametrize("query", [None, "", "   ", "~~~***"])
def test_invalid_or_empty_input_is_lossy_and_empty(query: str | None):
    """无效或清洗后为空的输入必须阻止第一层继续做整句分类。"""
    result = normalize_for_exact_match(query)  # type: ignore[arg-type]

    assert isinstance(result, CleaningResult)
    assert result.normalized_query == ""
    assert result.lossy_cleanup is True
