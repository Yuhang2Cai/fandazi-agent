"""三个意图路由消融方案的 confidence/probabilities 分析实验。

本文件只新增实验代码，不修改 decisionNode.py。
运行方式：
    C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/ablation_score_analysis.py
"""

from __future__ import annotations

import logging
import math
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from node.base_node import decisionNode
from tests.ablation_intent_routing import (
    OPTIMIZED_BUSINESS_SIGNALS,
    contains_optimized_business_signal,
)
from tests.compare_intent_routing import TEST_CASES


ROUTE_MAP = {
    "0": "ChatNode",
    "1": "sub_graph",
    "2": "FixedResponseNode",
}


@dataclass
class Prediction:
    route: str
    model_called: bool
    confidence: float | None = None
    probabilities: dict[str, float] | None = None
    error: str = ""


@dataclass
class CaseResult:
    index: int
    query: str
    expected: str
    predicted: str
    correct: bool
    model_called: bool
    confidence: float | None
    probabilities: dict[str, float] | None
    elapsed: float
    error: str = ""


@dataclass
class StrategyResult:
    name: str
    description: str
    cases: list[CaseResult]
    total_elapsed: float


def normalize_probabilities(value: Any) -> dict[str, float] | None:
    """将 SDK 返回的概率对象尽量转换为可统计的字典。"""
    if value is None:
        return None

    if isinstance(value, Mapping):
        raw_items = value.items()
    elif hasattr(value, "model_dump"):
        raw_items = value.model_dump().items()
    elif hasattr(value, "dict"):
        raw_items = value.dict().items()
    else:
        return None

    probabilities: dict[str, float] = {}
    for key, probability in raw_items:
        try:
            probabilities[str(key)] = float(probability)
        except (TypeError, ValueError):
            continue
    return probabilities or None


def call_decision_model(query: str) -> Prediction:
    response = decisionNode.client.system_one(
        model="decision-model-preview",
        state=query,
        questions={"route": decisionNode.ROUTER_QUESTION},
    )
    answer = response.choices["route"]
    choice = str(answer.choice)
    if choice not in ROUTE_MAP:
        raise ValueError(f"模型返回了未知路由: {choice!r}")

    return Prediction(
        route=ROUTE_MAP[choice],
        model_called=True,
        confidence=float(answer.confidence),
        probabilities=normalize_probabilities(answer.probabilities),
    )


def predict_pure_model(query: str) -> Prediction:
    return call_decision_model(query)


def predict_current(query: str) -> Prediction:
    if decisionNode._is_self_intro_without_business(query):
        return Prediction(route="FixedResponseNode", model_called=False)
    return call_decision_model(query)


def predict_optimized(query: str) -> Prediction:
    if decisionNode._is_self_intro_without_business(query):
        return Prediction(route="FixedResponseNode", model_called=False)
    if not contains_optimized_business_signal(query):
        return Prediction(route="ChatNode", model_called=False)
    return call_decision_model(query)


STRATEGIES: tuple[tuple[str, str, Callable[[str], Prediction]], ...] = (
    ("纯模型", "无规则，全部调用模型", predict_pure_model),
    ("当前方案", "只拦截问候，其余调用模型", predict_current),
    ("优化方案", "拦截问候和明确闲聊，其余调用模型", predict_optimized),
)


def run_strategy(
    name: str,
    description: str,
    predictor: Callable[[str], Prediction],
) -> StrategyResult:
    cases: list[CaseResult] = []
    started_at = time.perf_counter()

    for index, test_case in enumerate(TEST_CASES, start=1):
        case_started_at = time.perf_counter()
        prediction = Prediction(route="ERROR", model_called=False)
        try:
            prediction = predictor(test_case["query"])
        except Exception as exc:
            prediction = Prediction(
                route="ERROR",
                model_called=prediction.model_called,
                confidence=prediction.confidence,
                probabilities=prediction.probabilities,
                error=f"{type(exc).__name__}: {exc}",
            )

        cases.append(
            CaseResult(
                index=index,
                query=test_case["query"],
                expected=test_case["expected"],
                predicted=prediction.route,
                correct=prediction.route == test_case["expected"] and not prediction.error,
                model_called=prediction.model_called,
                confidence=prediction.confidence,
                probabilities=prediction.probabilities,
                elapsed=time.perf_counter() - case_started_at,
                error=prediction.error,
            )
        )

        if index % 10 == 0:
            print(f"{name}: 已完成 {index}/{len(TEST_CASES)}")

    return StrategyResult(
        name=name,
        description=description,
        cases=cases,
        total_elapsed=time.perf_counter() - started_at,
    )


def mean(values: list[float]) -> float:
    return statistics.mean(values) if values else math.nan


def fmt_score(value: float) -> str:
    return "N/A" if math.isnan(value) else f"{value:.4f}"


def get_bucket(confidence: float) -> str:
    if confidence < 0.5:
        return "<0.50"
    if confidence < 0.6:
        return "0.50-0.59"
    if confidence < 0.7:
        return "0.60-0.69"
    if confidence < 0.8:
        return "0.70-0.79"
    if confidence < 0.9:
        return "0.80-0.89"
    return "0.90-1.00"


def print_summary(results: list[StrategyResult]) -> None:
    print("\n基础汇总")
    print("-" * 110)
    print(f"{'方案':<10} {'准确率':<14} {'模型调用':>10} {'总耗时(s)':>12} {'平均耗时(s)':>14}")
    print("-" * 110)
    for result in results:
        correct = sum(case.correct for case in result.cases)
        model_calls = sum(case.model_called for case in result.cases)
        print(
            f"{result.name:<10} {correct}/{len(result.cases)} ({correct / len(result.cases):.2%}) "
            f"{model_calls:>10} {result.total_elapsed:>12.3f} "
            f"{result.total_elapsed / len(result.cases):>14.3f}"
        )


def print_score_summary(results: list[StrategyResult]) -> None:
    print("\nScore 总体分析（仅统计实际调用模型的样本）")
    print("-" * 110)
    print(
        f"{'方案':<10} {'有score':>10} {'正确均值':>12} {'错误均值':>12} "
        f"{'正确中位数':>14} {'错误中位数':>14} {'高分错误(>=0.7)':>18}"
    )
    print("-" * 110)

    for result in results:
        model_cases = [case for case in result.cases if case.model_called and case.confidence is not None]
        correct_scores = [case.confidence for case in model_cases if case.correct]
        wrong_scores = [case.confidence for case in model_cases if not case.correct]
        high_confidence_errors = sum(score >= 0.7 for score in wrong_scores)
        print(
            f"{result.name:<10} {len(model_cases):>10} "
            f"{fmt_score(mean(correct_scores)):>12} {fmt_score(mean(wrong_scores)):>12} "
            f"{fmt_score(statistics.median(correct_scores) if correct_scores else math.nan):>14} "
            f"{fmt_score(statistics.median(wrong_scores) if wrong_scores else math.nan):>14} "
            f"{high_confidence_errors:>18}"
        )

    print("\nScore 分桶准确率")
    print("-" * 90)
    bucket_order = ("<0.50", "0.50-0.59", "0.60-0.69", "0.70-0.79", "0.80-0.89", "0.90-1.00")
    for result in results:
        print(f"\n{result.name}")
        for bucket in bucket_order:
            bucket_cases = [
                case for case in result.cases
                if case.model_called and case.confidence is not None and get_bucket(case.confidence) == bucket
            ]
            if not bucket_cases:
                print(f"  {bucket}: 无样本")
                continue
            correct = sum(case.correct for case in bucket_cases)
            print(f"  {bucket}: {correct}/{len(bucket_cases)} ({correct / len(bucket_cases):.2%})")


def print_class_score_summary(results: list[StrategyResult]) -> None:
    print("\n按意图和正确性分析 score")
    print("-" * 110)
    for result in results:
        print(f"\n{result.name}")
        for label in ("ChatNode", "sub_graph", "FixedResponseNode"):
            group = [
                case for case in result.cases
                if case.expected == label and case.model_called and case.confidence is not None
            ]
            correct_scores = [case.confidence for case in group if case.correct]
            wrong_scores = [case.confidence for case in group if not case.correct]
            print(
                f"  {label}: 模型样本 {len(group)}，"
                f"正确均值 {fmt_score(mean(correct_scores))}，"
                f"错误均值 {fmt_score(mean(wrong_scores))}"
            )


def print_high_confidence_errors(results: list[StrategyResult]) -> None:
    print("\n高置信度错误样例（confidence >= 0.7）")
    print("-" * 110)
    for result in results:
        errors = [
            case for case in result.cases
            if case.model_called and not case.correct and case.confidence is not None and case.confidence >= 0.7
        ]
        print(f"{result.name}: {len(errors)} 条")
        for case in errors[:20]:
            print(
                f"  {case.index:>3}. {case.query} | "
                f"期望={case.expected} | 预测={case.predicted} | "
                f"confidence={case.confidence:.4f} | probabilities={case.probabilities}"
            )


def main() -> None:
    logging.disable(logging.CRITICAL)
    print("=" * 110)
    print("意图路由消融 Score 分析")
    print(f"测试样例: {len(TEST_CASES)} 条")
    print("=" * 110)

    results = [
        run_strategy(name, description, predictor)
        for name, description, predictor in STRATEGIES
    ]
    print_summary(results)
    print_score_summary(results)
    print_class_score_summary(results)
    print_high_confidence_errors(results)


if __name__ == "__main__":
    main()
