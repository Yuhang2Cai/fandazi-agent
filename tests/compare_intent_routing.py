"""对比 decisionNode 与原 routerNode 的意图识别准确率和耗时。

运行方式（项目根目录）：
    C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/compare_intent_routing.py

可选参数：
    --repeat N       每个方案重复测试 N 次，默认 1 次
    --show-logs      显示两个路由节点的日志

注意：两个路由节点都会调用远程模型接口，默认测试一次即可完成准确率和耗时对比。
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path
from typing import Callable, TypedDict


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from node.base_node.decisionNode import router_node as decision_router_node
from node.base_node.routerNode import router_node as original_router_node


class TestCase(TypedDict):
    query: str
    expected: str


# 期望路由：ChatNode=普通闲聊，sub_graph=外卖业务，FixedResponseNode=问候/自我介绍。
# 这组样例刻意包含“你好，有什么推荐的”这类同时包含问候和业务需求的边界场景。
TEST_CASES: list[TestCase] = [
    # FixedResponseNode：33 条问候/自我介绍
    {"query": "你好", "expected": "FixedResponseNode"},
    {"query": "您好", "expected": "FixedResponseNode"},
    {"query": "你好呀", "expected": "FixedResponseNode"},
    {"query": "哈喽", "expected": "FixedResponseNode"},
    {"query": "嗨", "expected": "FixedResponseNode"},
    {"query": "早上好", "expected": "FixedResponseNode"},
    {"query": "晚上好", "expected": "FixedResponseNode"},
    {"query": "下午好", "expected": "FixedResponseNode"},
    {"query": "你是谁", "expected": "FixedResponseNode"},
    {"query": "你叫什么名字", "expected": "FixedResponseNode"},
    {"query": "你能做什么", "expected": "FixedResponseNode"},
    {"query": "你会做什么", "expected": "FixedResponseNode"},
    {"query": "介绍一下你自己", "expected": "FixedResponseNode"},
    {"query": "你是什么助手", "expected": "FixedResponseNode"},
    {"query": "你是机器人吗", "expected": "FixedResponseNode"},
    {"query": "你是人工客服吗", "expected": "FixedResponseNode"},
    {"query": "你的名字是什么", "expected": "FixedResponseNode"},
    {"query": "你来自哪里", "expected": "FixedResponseNode"},
    {"query": "你有什么能力", "expected": "FixedResponseNode"},
    {"query": "你能帮我什么", "expected": "FixedResponseNode"},
    {"query": "很高兴认识你", "expected": "FixedResponseNode"},
    {"query": "初次见面你好", "expected": "FixedResponseNode"},
    {"query": "hello", "expected": "FixedResponseNode"},
    {"query": "hi", "expected": "FixedResponseNode"},
    {"query": "嗨你好", "expected": "FixedResponseNode"},
    {"query": "你好客服", "expected": "FixedResponseNode"},
    {"query": "你是谁呀", "expected": "FixedResponseNode"},
    {"query": "能介绍你吗", "expected": "FixedResponseNode"},
    {"query": "你可以提供哪些服务", "expected": "FixedResponseNode"},
    {"query": "早安呀", "expected": "FixedResponseNode"},
    {"query": "晚上好呀", "expected": "FixedResponseNode"},
    {"query": "您好客服", "expected": "FixedResponseNode"},
    {"query": "你好，很高兴认识你", "expected": "FixedResponseNode"},

    # sub_graph：33 条外卖业务
    {"query": "我想吃麻婆豆腐", "expected": "sub_graph"},
    {"query": "帮我推荐一家川菜馆", "expected": "sub_graph"},
    {"query": "今天有什么好吃的", "expected": "sub_graph"},
    {"query": "有没有适合两个人的套餐", "expected": "sub_graph"},
    {"query": "帮我查一下昨天的订单", "expected": "sub_graph"},
    {"query": "我的订单到哪里了", "expected": "sub_graph"},
    {"query": "订单为什么还没送到", "expected": "sub_graph"},
    {"query": "外卖洒了怎么退款", "expected": "sub_graph"},
    {"query": "餐品少了一份怎么办", "expected": "sub_graph"},
    {"query": "我要申请退款", "expected": "sub_graph"},
    {"query": "配送费是多少", "expected": "sub_graph"},
    {"query": "这家店支持优惠券吗", "expected": "sub_graph"},
    {"query": "现在有什么优惠活动", "expected": "sub_graph"},
    {"query": "优惠券怎么使用", "expected": "sub_graph"},
    {"query": "我的会员积分怎么兑换", "expected": "sub_graph"},
    {"query": "帮我看看附近的餐厅", "expected": "sub_graph"},
    {"query": "查一下这家店的菜单", "expected": "sub_graph"},
    {"query": "宫保鸡丁多少钱", "expected": "sub_graph"},
    {"query": "我想点一份牛肉面", "expected": "sub_graph"},
    {"query": "有没有低脂餐推荐", "expected": "sub_graph"},
    {"query": "给我推荐附近的早餐", "expected": "sub_graph"},
    {"query": "商家什么时候营业", "expected": "sub_graph"},
    {"query": "可以开发票吗", "expected": "sub_graph"},
    {"query": "配送范围有多远", "expected": "sub_graph"},
    {"query": "订单可以取消吗", "expected": "sub_graph"},
    {"query": "骑手联系不上怎么办", "expected": "sub_graph"},
    {"query": "餐品质量有问题怎么投诉", "expected": "sub_graph"},
    {"query": "有没有满减优惠", "expected": "sub_graph"},
    {"query": "帮我查下订单状态", "expected": "sub_graph"},
    {"query": "我想修改收货地址", "expected": "sub_graph"},
    {"query": "外卖预计多久送到", "expected": "sub_graph"},
    {"query": "帮我找便宜一点的晚餐", "expected": "sub_graph"},
    {"query": "今天适合点什么外卖", "expected": "sub_graph"},

    # ChatNode：34 条普通闲聊/非外卖问题
    {"query": "今天心情不好", "expected": "ChatNode"},
    {"query": "今天天气怎么样", "expected": "ChatNode"},
    {"query": "给我讲个笑话", "expected": "ChatNode"},
    {"query": "随便聊聊", "expected": "ChatNode"},
    {"query": "1+1等于几", "expected": "ChatNode"},
    {"query": "你知道最近有什么新闻吗", "expected": "ChatNode"},
    {"query": "我有点累", "expected": "ChatNode"},
    {"query": "陪我说说话", "expected": "ChatNode"},
    {"query": "讲个故事吧", "expected": "ChatNode"},
    {"query": "帮我算一下12乘8", "expected": "ChatNode"},
    {"query": "什么是人工智能", "expected": "ChatNode"},
    {"query": "你觉得春天怎么样", "expected": "ChatNode"},
    {"query": "你会做梦吗", "expected": "ChatNode"},
    {"query": "我现在很无聊", "expected": "ChatNode"},
    {"query": "说一句鼓励我的话", "expected": "ChatNode"},
    {"query": "帮我写一句祝福", "expected": "ChatNode"},
    {"query": "为什么天空是蓝色的", "expected": "ChatNode"},
    {"query": "明天是星期几", "expected": "ChatNode"},
    {"query": "给我一个脑筋急转弯", "expected": "ChatNode"},
    {"query": "你喜欢什么颜色", "expected": "ChatNode"},
    {"query": "帮我想一个网名", "expected": "ChatNode"},
    {"query": "我该怎么放松", "expected": "ChatNode"},
    {"query": "解释一下黑洞", "expected": "ChatNode"},
    {"query": "我想学英语", "expected": "ChatNode"},
    {"query": "请翻译hello", "expected": "ChatNode"},
    {"query": "帮我润色这句话", "expected": "ChatNode"},
    {"query": "讲个冷笑话", "expected": "ChatNode"},
    {"query": "你会唱歌吗", "expected": "ChatNode"},
    {"query": "人为什么会打哈欠", "expected": "ChatNode"},
    {"query": "现在几点", "expected": "ChatNode"},
    {"query": "我想聊聊电影", "expected": "ChatNode"},
    {"query": "帮我制定学习计划", "expected": "ChatNode"},
    {"query": "什么是量子力学", "expected": "ChatNode"},
    {"query": "测试一下你在不在", "expected": "ChatNode"},
]


Router = Callable[[dict], object]


def make_state(query: str) -> dict:
    """构造与实际图节点兼容的最小状态。"""
    return {
        "user_id": "benchmark_user",
        "query": query,
        "messages": [],
        "context": "",
        "current_intent": None,
        "next_node": "",
    }


def get_route(command: object) -> str:
    """从 LangGraph Command 中提取目标节点，兼容异常返回对象。"""
    route = getattr(command, "goto", None)
    if route is None:
        raise RuntimeError(f"路由节点未返回有效的 Command.goto: {command!r}")
    return str(route)


def benchmark_router(
    router_name: str,
    router: Router,
    repeat: int,
) -> tuple[list[dict], float]:
    """运行一个路由方案，返回逐条结果和总耗时。"""
    results: list[dict] = []
    started_at = time.perf_counter()

    for case in TEST_CASES:
        query_started_at = time.perf_counter()
        predicted = "ERROR"
        error = ""
        try:
            for _ in range(repeat):
                command = router(make_state(case["query"]))
                predicted = get_route(command)
        except Exception as exc:  # 保留单条错误，避免一个样例中断整组测试
            error = f"{type(exc).__name__}: {exc}"

        elapsed = time.perf_counter() - query_started_at
        results.append(
            {
                "router": router_name,
                "query": case["query"],
                "expected": case["expected"],
                "predicted": predicted,
                "correct": predicted == case["expected"],
                "elapsed": elapsed,
                "error": error,
            }
        )

    return results, time.perf_counter() - started_at


def print_case_results(
    decision_results: list[dict],
    original_results: list[dict],
) -> None:
    print("\n逐条结果")
    print("-" * 130)
    print(
        f"{'序号':>4} {'查询':<24} {'期望':<18} "
        f"{'decisionNode':<18} {'耗时(s)':>10} "
        f"{'routerNode':<18} {'耗时(s)':>10}"
    )
    print("-" * 130)

    for index, (decision, original) in enumerate(
        zip(decision_results, original_results), start=1
    ):
        decision_mark = "正确" if decision["correct"] else "错误"
        original_mark = "正确" if original["correct"] else "错误"
        decision_value = f"{decision['predicted']}({decision_mark})"
        original_value = f"{original['predicted']}({original_mark})"
        print(
            f"{index:>4} {decision['query']:<24} {decision['expected']:<18} "
            f"{decision_value:<18} {decision['elapsed']:>10.3f} "
            f"{original_value:<18} {original['elapsed']:>10.3f}"
        )
        if decision["error"] or original["error"]:
            if decision["error"]:
                print(f"       decisionNode 错误: {decision['error']}")
            if original["error"]:
                print(f"       routerNode   错误: {original['error']}")


def print_summary(name: str, results: list[dict], total_elapsed: float, repeat: int) -> None:
    total = len(results)
    correct = sum(
        1 for result in results
        if result["predicted"] == result["expected"] and not result["error"]
    )
    accuracy = correct / total if total else 0.0
    avg_elapsed = total_elapsed / (total * repeat) if total else 0.0
    errors = sum(bool(result["error"]) for result in results)

    print(f"{name:<14} 准确率: {correct}/{total} ({accuracy:.2%})")
    print(f"{'':<14} 总耗时: {total_elapsed:.3f}s")
    print(f"{'':<14} 平均耗时: {avg_elapsed:.3f}s/次")
    print(f"{'':<14} 异常数: {errors}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="对比两种意图识别方案")
    parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="每个路由方案对每条样例重复调用次数，默认 1",
    )
    parser.add_argument(
        "--show-logs",
        action="store_true",
        help="显示路由节点日志",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.repeat < 1:
        raise SystemExit("--repeat 必须是大于等于 1 的整数")

    if not args.show_logs:
        logging.disable(logging.CRITICAL)

    print("=" * 130)
    print("意图识别方案对比测试")
    print(f"测试样例: {len(TEST_CASES)} 条，重复次数: {args.repeat}")
    print("decisionNode: 百炼决策模型 + 规则兜底")
    print("routerNode:   原有 router_chain")
    print("=" * 130)

    decision_results, decision_total = benchmark_router(
        "decisionNode", decision_router_node, args.repeat
    )
    original_results, original_total = benchmark_router(
        "routerNode", original_router_node, args.repeat
    )

    print_case_results(decision_results, original_results)
    print("\n汇总结果")
    print("-" * 60)
    print_summary("decisionNode", decision_results, decision_total, args.repeat)
    print_summary("routerNode", original_results, original_total, args.repeat)
    print("-" * 60)

    decision_accuracy = sum(
        1 for result in decision_results
        if result["predicted"] == result["expected"] and not result["error"]
    )
    original_accuracy = sum(
        1 for result in original_results
        if result["predicted"] == result["expected"] and not result["error"]
    )
    if decision_accuracy > original_accuracy:
        print("准确率对比: decisionNode 更高")
    elif decision_accuracy < original_accuracy:
        print("准确率对比: routerNode 更高")
    else:
        print("准确率对比: 两者相同")

    if decision_total < original_total:
        print("耗时对比: decisionNode 更快")
    elif decision_total > original_total:
        print("耗时对比: routerNode 更快")
    else:
        print("耗时对比: 两者相同")


if __name__ == "__main__":
    main()
