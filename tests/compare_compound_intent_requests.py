"""比较一次多问题请求与两个并发隔离请求的复合意图识别效果。"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, TypedDict

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from intent.decision_model_adapter import build_decision_state
from intent.models import INTENT_NAMES, IntentTemplate


class CompoundCase(TypedDict):
    """定义一条复合意图评测样本。"""

    query: str
    expected_mode: str
    expected_intent: str
    expected_tasks: list[str]


def _simple(intent: str, queries: tuple[str, ...]) -> tuple[CompoundCase, ...]:
    """构造同一主意图下的简单请求样本。"""
    if len(queries) != 5:
        raise ValueError(f"简单意图 {intent} 必须包含 5 条样本")
    return tuple(
        {
            "query": query,
            "expected_mode": "simple",
            "expected_intent": intent,
            "expected_tasks": [intent],
        }
        for query in queries
    )


def _composite(
    intent: str,
    tasks: tuple[str, ...],
    queries: tuple[str, ...],
) -> tuple[CompoundCase, ...]:
    """构造包含多个独立动作的复合请求样本。"""
    if len(queries) != 6:
        raise ValueError(f"复合意图 {intent} 必须包含 6 条样本")
    return tuple(
        {
            "query": query,
            "expected_mode": "composite",
            "expected_intent": intent,
            "expected_tasks": list(tasks),
        }
        for query in queries
    )


# 简单集覆盖 12 类意图，每类 5 条，共 60 条。
SIMPLE_CASES: tuple[CompoundCase, ...] = sum(
    (
        _simple("greeting", ("你好", "您好", "你是谁", "你能做什么", "介绍一下你自己")),
        _simple("chitchat", ("今天心情不好", "给我讲个笑话", "随便聊聊", "今天天气怎么样", "我想聊聊电影")),
        _simple("restaurant_recommendation", ("帮我找附近的火锅店", "推荐一家川菜馆", "人均100元的餐厅有哪些", "帮我找日料店", "附近有什么早餐店")),
        _simple("dish_recommendation", ("今天晚饭吃什么", "推荐一道下饭菜", "有什么好吃的面条", "推荐几道川菜", "早餐吃什么")),
        _simple("restaurant_info", ("这家店几点关门", "餐厅地址在哪里", "这家店电话多少", "这家店人均多少钱", "店里有包间吗")),
        _simple("review_query", ("这家店评分多少", "这家餐厅口碑怎么样", "大家评价好吗", "这家店值得去吗", "帮我看一下真实评价")),
        _simple("order", ("我的订单到哪了", "帮我查昨天的订单", "订单为什么还没送到", "配送员到哪里了", "订单可以取消吗")),
        _simple("coupon", ("优惠券怎么使用", "现在有什么满减活动", "这家店支持团购吗", "会员积分怎么兑换", "哪里可以领优惠券")),
        _simple("refund_after_sale", ("外卖洒了怎么退款", "我要申请退款", "餐品少了一份怎么办", "收到的餐品坏了", "订单如何申请售后")),
        _simple("complaint", ("我要投诉骑手", "怎么投诉这家商户", "我要投诉平台客服", "商家服务态度很差", "投诉配送超时")),
        _simple("faq", ("平台支持开发票吗", "怎么修改账号信息", "配送费怎么计算", "如何联系在线客服", "退款规则是什么")),
        _simple("out_of_scope", ("帮我修电脑", "写一首诗给我", "解释一下量子力学", "帮我制定学习计划", "帮我写一段代码")),
    ),
    (),
)

# 复合集覆盖常见业务组合，每个主意图 6 条，共 60 条。
COMPOSITE_CASES: tuple[CompoundCase, ...] = sum(
    (
        _composite("restaurant_recommendation", ("restaurant_recommendation", "review_query", "coupon"), ("你好，找一家川菜馆，看看评分和优惠券", "帮我推荐附近火锅店，再比较一下口碑和团购", "找一家人均100元的餐厅，看看评分和有没有优惠", "推荐适合约会的日料店，并查询评价和优惠", "帮我找附近早餐店，按评分排序并看看优惠", "推荐一家适合聚餐的餐厅，再查包间和团购")),
        _composite("dish_recommendation", ("dish_recommendation", "restaurant_recommendation"), ("我想吃麻婆豆腐，推荐一家附近的店", "推荐一道低脂菜，再找一家能点到的餐厅", "想吃牛肉面，帮我找店并看看评分", "推荐两道川菜，顺便找附近的川菜馆", "今天晚饭吃什么，帮我找一家适合的店", "推荐甜品，并看看附近哪家店有")),
        _composite("restaurant_info", ("restaurant_info", "review_query"), ("查一下这家店的地址和评分", "这家店几点关门，口碑怎么样", "告诉我电话和人均，再看看评价", "这家店有包间吗，大家评价如何", "查营业时间和停车信息，再看看评分", "这家店菜单价格和评价怎么样")),
        _composite("review_query", ("review_query", "restaurant_recommendation"), ("找评分高的餐厅并看看真实评价", "推荐口碑好的火锅店，再比较评分", "帮我找评价好的日料店", "看看附近哪些店评分高并推荐一家", "我想看评价，顺便推荐值得去的店", "按口碑推荐餐厅并查询差评")),
        _composite("order", ("order", "refund_after_sale"), ("订单还没到，我想查状态并申请退款", "帮我查订单，餐品少了还要申请售后", "订单显示送达但没收到，帮我查询并退款", "查一下配送员位置，超时了我要投诉", "订单可以取消吗，已经付款了怎么处理", "帮我修改订单地址并确认配送状态")),
        _composite("coupon", ("coupon", "order"), ("看看这笔订单能用什么优惠券并查状态", "帮我找优惠券，再看看订单是否能使用", "会员积分怎么兑换，兑换后能查订单吗", "查询团购优惠并看看我的订单", "这笔订单的优惠券用不了，帮我处理", "找满减活动并确认这家店是否支持")),
        _composite("refund_after_sale", ("refund_after_sale", "complaint"), ("餐品洒了我要退款并投诉骑手", "商家拒绝退款，帮我申请售后并投诉", "餐品少了，我要退款并投诉商家", "订单有问题，帮我退款并联系平台投诉", "收到坏餐品，申请退款后还要投诉商家", "配送超时又餐品损坏，我要退款和投诉")),
        _composite("complaint", ("complaint", "refund_after_sale"), ("我要投诉商家并申请这笔订单退款", "骑手态度很差，帮我投诉并处理订单", "投诉配送超时，餐品也凉了想退款", "商家服务很差，帮我投诉并申请售后", "投诉平台客服并查询退款进度", "骑手没送到家，投诉后我要退款")),
        _composite("faq", ("faq", "order"), ("怎么开发票，顺便查一下订单发票状态", "配送费怎么算，帮我看这笔订单", "如何修改地址并查询订单是否支持", "退款规则是什么，我的订单能不能退", "怎么联系客服处理我的订单", "平台配送范围是什么，帮我看订单能否配送")),
        _composite("out_of_scope", ("out_of_scope", "restaurant_recommendation"), ("帮我查电脑维修店附近有没有餐厅", "我想学编程，顺便推荐一家咖啡店", "帮我写诗，再推荐一个吃饭的地方", "解释量子力学，然后找一家火锅店", "帮我制定学习计划，晚上推荐一家餐厅", "翻译这句话，再帮我找附近的川菜馆")),
    ),
    (),
)

EVALUATION_CASES: tuple[CompoundCase, ...] = SIMPLE_CASES + COMPOSITE_CASES


def _choice_question(template: IntentTemplate) -> dict[str, Any]:
    """构造只询问主意图的 choice 问题。"""
    return template.to_choice_question()


def _complexity_question() -> dict[str, Any]:
    """构造只判断复合任务的二元问题。"""
    return {
        "type": "noul",
        "instructions": "用户请求是否包含两个或以上需要独立执行的任务？",
        "criteria": {
            "true": "包含多个独立业务动作、多个查询目标或明确的先后依赖",
            "false": "只有一个主要任务；礼貌性问候不算独立任务",
        },
    }


def _usage(result: Any) -> dict[str, int]:
    """提取 SDK 返回的 token 用量，缺失时使用零。"""
    usage = getattr(result, "usage", None)
    return {
        "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
    }


def _parse_complexity(result: Any) -> tuple[str, float]:
    """解析 noul 问题并转换为 simple/composite。"""
    answer = result.nouls["is_composite"]
    probability = float(answer.noul)
    return ("composite" if probability >= 0.5 else "simple", max(probability, 1 - probability))


def _parse_intent(result: Any) -> tuple[str | None, float]:
    """解析 choice 问题并拒绝未知意图。"""
    answer = result.choices["intent"]
    intent = answer.choice
    if intent not in INTENT_NAMES:
        raise ValueError(f"未知意图：{intent}")
    return intent, float(answer.confidence)


def run_joint(client: Any, template: IntentTemplate, query: str) -> dict[str, Any]:
    """一次请求同时询问复杂度和主意图。"""
    result = client.system_one(
        model="decision-model-preview",
        state=build_decision_state(query),
        questions={
            "is_composite": _complexity_question(),
            "intent": _choice_question(template),
        },
    )
    mode, mode_confidence = _parse_complexity(result)
    intent, intent_confidence = _parse_intent(result)
    usage = _usage(result)
    return {
        "mode": mode,
        "mode_confidence": mode_confidence,
        "intent": intent,
        "intent_confidence": intent_confidence,
        "api_calls": 1,
        "input_tokens": usage["input_tokens"],
        "output_tokens": usage["output_tokens"],
    }


def run_concurrent(client_factory: Any, template: IntentTemplate, query: str) -> dict[str, Any]:
    """并发发送复杂度和主意图两个隔离请求。"""
    state = build_decision_state(query)

    def ask_complexity() -> Any:
        """发送独立的复杂度判断请求。"""
        return client_factory().system_one(
            model="decision-model-preview",
            state=state,
            questions={"is_composite": _complexity_question()},
        )

    def ask_intent() -> Any:
        """发送独立的主意图判断请求。"""
        return client_factory().system_one(
            model="decision-model-preview",
            state=state,
            questions={"intent": _choice_question(template)},
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        complexity_future = executor.submit(ask_complexity)
        intent_future = executor.submit(ask_intent)
        complexity_result = complexity_future.result()
        intent_result = intent_future.result()

    mode, mode_confidence = _parse_complexity(complexity_result)
    intent, intent_confidence = _parse_intent(intent_result)
    complexity_usage = _usage(complexity_result)
    intent_usage = _usage(intent_result)
    return {
        "mode": mode,
        "mode_confidence": mode_confidence,
        "intent": intent,
        "intent_confidence": intent_confidence,
        "api_calls": 2,
        "input_tokens": complexity_usage["input_tokens"] + intent_usage["input_tokens"],
        "output_tokens": complexity_usage["output_tokens"] + intent_usage["output_tokens"],
    }


def _percentile(values: list[float], percentile: float) -> float:
    """使用最近秩法计算耗时百分位。"""
    if not values:
        return 0.0
    return sorted(values)[max(0, math.ceil(percentile * len(values)) - 1)]


def calculate_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """计算复杂度、主意图、联合准确率和资源指标。"""
    total = len(rows)
    valid_rows = [row for row in rows if row.get("error") is None]
    simple_rows = [row for row in valid_rows if row["expected_mode"] == "simple"]
    composite_rows = [row for row in valid_rows if row["expected_mode"] == "composite"]
    mode_correct = [row for row in valid_rows if row["mode"] == row["expected_mode"]]
    intent_correct = [row for row in valid_rows if row["intent"] == row["expected_intent"]]
    joint_correct = [
        row for row in valid_rows
        if row["mode"] == row["expected_mode"] and row["intent"] == row["expected_intent"]
    ]

    def accuracy(items: list[dict[str, Any]], key: str) -> float:
        """计算指定字段的准确率。"""
        return sum(row[key] == row[f"expected_{key}"] for row in items) / len(items) if items else 0.0

    latencies = [float(row["latency_ms"]) for row in rows]
    return {
        "total": total,
        "valid": len(valid_rows),
        "request_failure_rate": (total - len(valid_rows)) / total if total else 0.0,
        "mode_accuracy": len(mode_correct) / len(valid_rows) if valid_rows else 0.0,
        "simple_mode_accuracy": sum(row["mode"] == "simple" for row in simple_rows) / len(simple_rows) if simple_rows else 0.0,
        "composite_mode_accuracy": sum(row["mode"] == "composite" for row in composite_rows) / len(composite_rows) if composite_rows else 0.0,
        "intent_accuracy": len(intent_correct) / len(valid_rows) if valid_rows else 0.0,
        "joint_accuracy": len(joint_correct) / len(valid_rows) if valid_rows else 0.0,
        "avg_latency_ms": sum(latencies) / total if total else 0.0,
        "p95_latency_ms": _percentile(latencies, 0.95),
        "avg_api_calls": sum(row["api_calls"] for row in rows) / total if total else 0.0,
        "avg_input_tokens": sum(row.get("input_tokens", 0) for row in rows) / total if total else 0.0,
        "avg_output_tokens": sum(row.get("output_tokens", 0) for row in rows) / total if total else 0.0,
    }


def run_suite(
    name: str,
    runner: Any,
    cases: tuple[CompoundCase, ...],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """按相同顺序运行一组方案并记录逐条结果。"""
    rows: list[dict[str, Any]] = []
    for index, case in enumerate(cases, start=1):
        started_at = time.perf_counter()
        row: dict[str, Any] = {
            "case_id": index,
            "query": case["query"],
            "expected_mode": case["expected_mode"],
            "expected_intent": case["expected_intent"],
            "expected_tasks": case["expected_tasks"],
            "scheme": name,
        }
        try:
            result = runner(case["query"])
            row.update(result)
            row["error"] = None
        except Exception as exc:
            row.update(
                {
                    "mode": None,
                    "intent": None,
                    "mode_confidence": 0.0,
                    "intent_confidence": 0.0,
                    "api_calls": 1 if name == "joint" else 2,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        row["latency_ms"] = max(0, int((time.perf_counter() - started_at) * 1000))
        rows.append(row)
    return rows, calculate_metrics(rows)


def _build_clients() -> tuple[Any, Any]:
    """创建联合请求客户端和并发请求客户端工厂。"""
    from typesafe_sdk import TypeSafeClient

    api_key = os.environ["DASHSCOPE_API_KEY"]
    base_url = "https://ws-9h27jfsn38izuj2y.cn-beijing.maas.aliyuncs.com/compatible-mode"
    return (
        TypeSafeClient(api_key=api_key, base_url=base_url),
        lambda: TypeSafeClient(api_key=api_key, base_url=base_url),
    )


def main() -> None:
    """运行两种请求方案并写入脱敏实验报告。"""
    parser = argparse.ArgumentParser(description="比较复合意图的联合问题与并发隔离请求")
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "tests" / "results" / "compound_intent_request_comparison.json",
    )
    args = parser.parse_args()

    from intent.template_loader import load_intent_template

    template = load_intent_template(PROJECT_ROOT / "config" / "intent_templates.yaml")
    joint_client, concurrent_client_factory = _build_clients()
    joint_rows, joint_metrics = run_suite(
        "joint",
        lambda query: run_joint(joint_client, template, query),
        EVALUATION_CASES,
    )
    concurrent_rows, concurrent_metrics = run_suite(
        "concurrent",
        lambda query: run_concurrent(concurrent_client_factory, template, query),
        EVALUATION_CASES,
    )
    report = {
        "dataset": {
            "total": len(EVALUATION_CASES),
            "simple": len(SIMPLE_CASES),
            "composite": len(COMPOSITE_CASES),
        },
        "schemes": {
            "joint": joint_metrics,
            "concurrent": concurrent_metrics,
        },
        "rows": joint_rows + concurrent_rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("方案 | 复杂度准确率 | 主意图准确率 | 联合准确率 | 平均耗时 | P95 | 平均调用数 | 请求失败率")
    for name, metrics in report["schemes"].items():
        print(
            f"{name} | {metrics['mode_accuracy']:.2%} | {metrics['intent_accuracy']:.2%} | "
            f"{metrics['joint_accuracy']:.2%} | {metrics['avg_latency_ms']:.2f} ms | "
            f"{metrics['p95_latency_ms']:.2f} ms | {metrics['avg_api_calls']:.2f} | "
            f"{metrics['request_failure_rate']:.2%}"
        )
    print(f"结果文件: {args.output}")


if __name__ == "__main__":
    main()
