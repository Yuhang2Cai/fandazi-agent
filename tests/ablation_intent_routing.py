"""决策模型意图路由的消融测试。

对比三种策略：
1. pure_model：无规则，所有输入都调用决策模型。
2. current：只拦截问候/自我介绍，其余输入调用决策模型。
3. optimized：先拦截问候和明确闲聊，只有疑似外卖业务才调用决策模型。

运行方式：
    C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/ablation_intent_routing.py

可选参数：
    --repeat N       每种策略对每条样例重复调用 N 次，默认 1 次
    --show-logs      显示模型和路由日志
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from node.base_node import decisionNode
from tests.compare_intent_routing import TEST_CASES, make_state


ROUTE_NAMES = {
    "0": "ChatNode",
    "1": "sub_graph",
    "2": "FixedResponseNode",
}

# 这里使用相对具体的业务短语，避免“有什么”“吃”“退”等泛词误触发。
OPTIMIZED_BUSINESS_SIGNALS = (
    "外卖", "点餐", "点单", "点菜", "想吃", "吃什么", "推荐",
    "推荐美食", "推荐餐厅", "推荐菜", "菜品", "菜单", "餐厅",
    "商家", "订单", "餐品", "套餐", "早餐", "午餐", "晚餐", "低脂",
    "多少钱", "川菜", "麻婆豆腐", "牛肉面", "宫保鸡丁", "配送", "送到",
    "配送费", "物流", "退款", "售后", "投诉", "优惠券", "优惠活动",
    "优惠", "折扣", "会员", "积分", "发票", "骑手", "收货地址", "营业",
)


@dataclass
class Prediction:
    route: str
    model_called: bool
    confidence: float | None = None
    error: str = ""


@dataclass
class CaseResult:
    query: str
    expected: str
    predicted: str
    elapsed: float
    model_called: bool
    correct: bool
    error: str = ""


@dataclass
class StrategyResult:
    name: str
    description: str
    cases: list[CaseResult]
    total_elapsed: float
    model_calls: int


def call_decision_model(query: str) -> Prediction:
    """统一执行一次决策模型调用，保证三种策略使用相同模型逻辑。"""
    result = decisionNode.client.system_one(
        model="decision-model-preview",
        state=query,
        questions={"route": decisionNode.ROUTER_QUESTION},
    )
    answer = result.choices["route"]
    choice = str(answer.choice)
    confidence = float(answer.confidence)

    if confidence < decisionNode.CONFIDENCE_THRESHOLD:
        choice = "0"

    if choice not in ROUTE_NAMES:
        raise ValueError(f"模型返回了未知路由: {choice!r}")

    return Prediction(
        route=ROUTE_NAMES[choice],
        model_called=True,
        confidence=confidence,
    )


def contains_optimized_business_signal(query: str) -> bool:
    normalized_query = query.strip().lower()
    return any(signal in normalized_query for signal in OPTIMIZED_BUSINESS_SIGNALS)


def predict_pure_model(query: str) -> Prediction:
    """纯模型：全部输入都调用决策模型。"""
    return call_decision_model(query)


def predict_current(query: str) -> Prediction:
    """当前方案：只拦截问候/自我介绍，其余输入调用模型。"""
    if decisionNode._is_self_intro_without_business(query):
        return Prediction(route="FixedResponseNode", model_called=False)
    return call_decision_model(query)


def predict_optimized(query: str) -> Prediction:
    """优化方案：问候和明确闲聊直接路由，疑似业务才调用模型。"""
    if decisionNode._is_self_intro_without_business(query):
        return Prediction(route="FixedResponseNode", model_called=False)

    if not contains_optimized_business_signal(query):
        return Prediction(route="ChatNode", model_called=False)

    return call_decision_model(query)


Strategy = tuple[str, str, Callable[[str], Prediction]]


STRATEGIES: tuple[Strategy, ...] = (
    ("纯模型", "无规则，全部调用决策模型", predict_pure_model),
    ("当前方案", "只拦截问候/自我介绍，其余调用模型", predict_current),
    ("优化方案", "先识别问候和明确闲聊，只对疑似业务调用模型", predict_optimized),
)


def run_strategy(
    name: str,
    description: str,
    predictor: Callable[[str], Prediction],
    repeat: int,
) -> StrategyResult:
    cases: list[CaseResult] = []
    started_at = time.perf_counter()
    model_calls = 0

    for test_case in TEST_CASES:
        started_case_at = time.perf_counter()
        prediction = Prediction(route="ERROR", model_called=False)

        try:
            for _ in range(repeat):
                prediction = predictor(test_case["query"])
                model_calls += int(prediction.model_called)
        except Exception as exc:
            prediction = Prediction(
                route="ERROR",
                model_called=prediction.model_called,
                error=f"{type(exc).__name__}: {exc}",
            )

        elapsed = time.perf_counter() - started_case_at
        cases.append(
            CaseResult(
                query=test_case["query"],
                expected=test_case["expected"],
                predicted=prediction.route,
                elapsed=elapsed,
                model_called=prediction.model_called,
                correct=prediction.route == test_case["expected"] and not prediction.error,
                error=prediction.error,
            )
        )

    return StrategyResult(
        name=name,
        description=description,
        cases=cases,
        total_elapsed=time.perf_counter() - started_at,
        model_calls=model_calls,
    )


def accuracy(cases: list[CaseResult]) -> tuple[int, int, float]:
    correct = sum(case.correct for case in cases)
    total = len(cases)
    return correct, total, correct / total if total else 0.0


def print_summary(results: list[StrategyResult], repeat: int) -> None:
    print("\n汇总对比")
    print("-" * 110)
    print(f"{'方案':<10} {'准确率':<14} {'总耗时(s)':>12} {'平均耗时(s)':>14} {'模型调用次数':>14}")
    print("-" * 110)

    for result in results:
        correct, total, rate = accuracy(result.cases)
        calls_per_run = len(TEST_CASES) * repeat
        average_elapsed = result.total_elapsed / calls_per_run if calls_per_run else 0.0
        print(
            f"{result.name:<10} {correct}/{total} ({rate:.2%}) "
            f"{result.total_elapsed:>12.3f} {average_elapsed:>14.3f} "
            f"{result.model_calls:>14}"
        )

    print("\n各意图准确率")
    print("-" * 80)
    for result in results:
        labels = ("ChatNode", "sub_graph", "FixedResponseNode")
        parts = []
        for label in labels:
            label_cases = [case for case in result.cases if case.expected == label]
            correct, total, rate = accuracy(label_cases)
            parts.append(f"{label}: {correct}/{total} ({rate:.2%})")
        print(f"{result.name}: " + " | ".join(parts))


def print_cases(results: list[StrategyResult]) -> None:
    print("\n逐条结果")
    print("-" * 150)
    print(
        f"{'序号':>4} {'查询':<24} {'期望':<18} "
        f"{'纯模型':<22} {'当前方案':<22} {'优化方案':<22}"
    )
    print("-" * 150)

    for index, test_case in enumerate(TEST_CASES, start=1):
        values = []
        for result in results:
            case = result.cases[index - 1]
            mark = "正确" if case.correct else "错误"
            model_mark = "模型" if case.model_called else "规则"
            values.append(f"{case.predicted}({mark},{model_mark})")
        print(
            f"{index:>4} {test_case['query']:<24} {test_case['expected']:<18} "
            f"{values[0]:<22} {values[1]:<22} {values[2]:<22}"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="决策模型意图路由消融测试")
    parser.add_argument("--repeat", type=int, default=1, help="每条样例重复次数，默认 1")
    parser.add_argument("--show-logs", action="store_true", help="显示路由和模型日志")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.repeat < 1:
        raise SystemExit("--repeat 必须是大于等于 1 的整数")

    if not args.show_logs:
        logging.disable(logging.CRITICAL)

    print("=" * 110)
    print("决策模型意图路由消融测试")
    print(f"测试样例: {len(TEST_CASES)} 条，重复次数: {args.repeat}")
    print("=" * 110)

    results = [
        run_strategy(name, description, predictor, args.repeat)
        for name, description, predictor in STRATEGIES
    ]

    for result in results:
        print(f"{result.name}: {result.description}")
    print_cases(results)
    print_summary(results, args.repeat)


if __name__ == "__main__":
    main()
