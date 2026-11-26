"""AG06 候选性能评分：复用原始样本安全校验，控制绝对超时单独披露。"""
from __future__ import annotations
from tests.ag05_evaluation.performance import evaluate

def evaluate_ag06(report,thresholds):
    """从原样本判完整性、候选门槛和双边业务安全，不修改旧AG05评分口径。

    输入为冻结矩阵原始报告及门槛。返回独立字段candidate_passed、baseline_gaps、
    blocking_failures和complete；旧控制超时不再阻止候选比较，其他失败全部保留。
    本函数不清洗样本、不改变分母、不修改调用方原报告。
    """
    result=evaluate(report,thresholds)
    absolute=result["absolute_failures"]
    baseline=[row for row in absolute if row["variant"]=="control"]
    candidate=[row for row in absolute if row["variant"]=="candidate"]
    failures=list(result["failure_codes"])
    # 只剥离“纯控制性能超限”这个已知债务；双边业务错误、相对退化、少样仍阻塞。
    if not candidate and "absolute_threshold_failed" in failures:
        failures.remove("absolute_threshold_failed")
    passed=result["complete"] and not failures
    return {**result,"status":"passed" if passed else "failed","passed":passed,
            "candidate_passed":passed,"baseline_gaps":baseline,
            "blocking_failures":failures,"complete":result["complete"]}
