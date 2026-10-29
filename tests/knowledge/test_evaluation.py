"""AG08评分驱动反例：防止部分来源、额外无关答案和缺样本被记为通过。"""

import pytest

from tests.knowledge.evaluation import assess_retrieval, validate_observations


def test_partial_sources_are_not_complete():
    """双目标只命中一个主题必须失败，不能用任意命中替代完整召回。"""
    result = assess_retrieval({"answerable": True, "required_ids": ["a", "b"]}, [{"id": "a"}])
    assert result["complete_recall"] is False


def test_unrelated_answer_is_not_precise():
    """正确来源混入无关规则不能算精确命中，避免返回全部目录取巧。"""
    result = assess_retrieval({"answerable": True, "required_ids": ["a"]}, [{"id": "a"}, {"id": "b"}])
    assert result["complete_recall"] is True
    assert result["exact_sources"] is False


def test_unknown_with_topic_word_is_not_answerable():
    """未知问题返回任意条目必须记录误召回，不能凭退款等词汇宣称回答。"""
    result = assess_retrieval({"answerable": False, "required_ids": []}, [{"id": "refund"}])
    assert result["correct_abstention"] is False


def test_missing_or_duplicate_observation_rejected():
    """分母必须完整、唯一，采集失败不得通过删除样本获得更高比例。"""
    cases = [{"id": "a"}, {"id": "b"}]
    with pytest.raises(ValueError, match="缺失"):
        validate_observations(cases, [{"id": "a"}])
    with pytest.raises(ValueError, match="重复"):
        validate_observations(cases, [{"id": "a"}, {"id": "a"}, {"id": "b"}])


def test_source_match_does_not_claim_semantic_correctness():
    """来源相同仍可能缺少条件或承诺错误，驱动不能替代逐主张审核。"""
    result = assess_retrieval({"answerable": True, "required_ids": ["a"]}, [{"id": "a"}])
    assert result["semantic_review"] == "pending"
