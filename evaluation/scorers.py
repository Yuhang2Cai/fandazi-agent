"""可插拔评分接口：严格区分错误与未测，按实际分母及线性分位数汇总。"""
from importlib import import_module
from typing import Protocol
from evaluation.models import ScenarioCase, EvaluationResult


class Scorer(Protocol):
    """替换实现只需提供score；返回True/False/None分别表示正确、错误、未观测。"""
    def score(self, case: ScenarioCase, result: EvaluationResult) -> dict[str, bool | None]: ...


class StrictScorer:
    """逐维度精确比较期望与观测；缺失字段绝不按默认成功填充。"""
    def score(self, case, result):
        """输入同一caseId场景和实测结果，返回有明确分母的评分。"""
        if case.case_id != result.case_id:
            raise ValueError("场景与结果编号不一致")
        return {key: result.observed[key] == value if key in result.observed else None
                for key, value in case.expected.items()}


def load_scorer(reference):
    """从部署者指定module:class加载插件；不是用户聊天输入，缺接口直接拒绝。"""
    module, name = reference.split(":", 1)
    scorer = getattr(import_module(module), name)()
    if not callable(getattr(scorer, "score", None)):
        raise TypeError("评分器缺少score方法")
    return scorer


def _quantile(values, p):
    """线性插值分位数；无样本时返回None，不制造零耗时。"""
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * p
    lo, hi = int(index), min(int(index) + 1, len(ordered) - 1)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (index - lo), 3)


def summarize(results, scores):
    """按各维度独立计数；耗时仅取实测结果，错误请求仍参与耗时观察。"""
    if len(results) != len(scores):
        raise ValueError("评分数与结果数不一致")
    dimensions = {}
    for key in sorted({key for score in scores for key in score}):
        values = [score.get(key) for score in scores]
        measured = sum(value is not None for value in values)
        passed = sum(value is True for value in values)
        dimensions[key] = dict(passed=passed, measured=measured, unmeasured=len(values)-measured,
                               accuracy=passed/measured if measured else None)
    # 只对真正观察到的有效内容计算分位数，同时给出缺测数量，避免混用进度首事件。
    content=[r.first_content_ms for r in results if r.first_content_ms is not None]
    return dict(schema_version="1", cases=len(results), dimensions=dimensions,
                latency_ms={"p50": _quantile([r.elapsed_ms for r in results], .5),
                            "p95": _quantile([r.elapsed_ms for r in results], .95)},
                first_event_ms={"p50": _quantile([r.first_event_ms for r in results if r.first_event_ms is not None], .5),
                                "p95": _quantile([r.first_event_ms for r in results if r.first_event_ms is not None], .95)},
                first_content_ms=dict(p50=_quantile(content,.5),p95=_quantile(content,.95),
                    measured=len(content),unmeasured=len(results)-len(content)))
