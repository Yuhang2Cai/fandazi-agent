"""验证可替换评测契约及统计分母；未观测不能冒充正确，评分替换不得耦合服务。"""
import pytest
from evaluation.models import ScenarioCase, EvaluationResult
from evaluation.scorers import StrictScorer, summarize, load_scorer


def test_unobserved_dimension_is_not_passed():
    """只有意图实测时，其余维度保持未测，不参与假通过率。"""
    case = ScenarioCase(case_id="one", query="你好", expected={"intent": "greeting", "dag": True})
    result = EvaluationResult(case_id="one", observed={"intent": "greeting"}, elapsed_ms=10)
    scores = StrictScorer().score(case, result)
    assert scores == {"intent": True, "dag": None}
    report = summarize([result], [scores])
    assert report["dimensions"]["dag"] == {"passed": 0, "measured": 0, "unmeasured": 1, "accuracy": None}


def test_quantiles_and_plugin_are_replaceable():
    """统计按真实耗时取线性分位数，插件通过公开协议加载而不修改执行器。"""
    results = [EvaluationResult(case_id=str(i), observed={}, elapsed_ms=value) for i, value in enumerate([10, 20, 30])]
    summary = summarize(results, [{}, {}, {}])
    assert summary["latency_ms"]["p50"] == 20
    assert summary["latency_ms"]["p95"] == pytest.approx(29)
    assert isinstance(load_scorer("evaluation.scorers:StrictScorer"), StrictScorer)


def test_versions_and_negative_time_rejected():
    """未知结构或负耗时直接拒绝，防止把不兼容结果静默混入历史统计。"""
    with pytest.raises(ValueError):
        EvaluationResult(case_id="bad", observed={}, elapsed_ms=-1)
    with pytest.raises(ValueError):
        ScenarioCase(schema_version="9", case_id="bad", query="你好", expected={})
