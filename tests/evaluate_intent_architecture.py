"""评测三层细粒度意图架构，并输出可复现的 JSON 结果。"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, TypedDict


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from intent.models import INTENT_NAMES, IntentDecision


class EvaluationCase(TypedDict):
    """描述一条带有唯一主标签的评测样本。"""

    query: str
    expected: str


class EvaluationRow(TypedDict, total=False):
    """描述一条决策结果及其可观测指标。"""

    query: str
    expected: str
    predicted: str
    confidence: float
    latency_ms: int
    source: str
    template_version: str
    correct: bool
    fallback_reason: str | None
    audit_error: str | None


class NullAuditRepository:
    """在线评测使用的内存审计替身，避免数据库连接耗时污染模型耗时。"""

    def record(self, decision: IntentDecision, query: str, metadata: dict[str, Any]) -> None:
        """忽略审计写入，评测结果仍保留编排器返回的全部字段。"""
        return None


def _cases_for(intent: str, queries: tuple[str, ...]) -> tuple[EvaluationCase, ...]:
    """将同一意图的 8 条文本转换为统一评测样本。"""
    if len(queries) != 8:
        raise ValueError(f"核心评测集的 {intent} 必须正好包含 8 条样本")
    return tuple({"query": query, "expected": intent} for query in queries)


# 核心集严格保持每类 8 条，用于公平比较 12 类意图的分类表现。
CORE_CASES: tuple[EvaluationCase, ...] = sum(
    (
        _cases_for("greeting", ("你好", "您好", "哈喽", "早上好", "你是谁", "你能做什么", "介绍一下你自己", "晚上好")),
        _cases_for("chitchat", ("今天心情不好", "给我讲个笑话", "随便聊聊", "讲个故事吧", "我现在很无聊", "今天天气怎么样", "说一句鼓励我的话", "我想聊聊电影")),
        _cases_for("restaurant_recommendation", ("帮我找附近的火锅店", "推荐适合约会的川菜馆", "人均一百元有哪些餐厅", "帮我找评分高的日料店", "附近有什么好吃的早餐店", "适合家庭聚餐的餐厅推荐", "附近有素食餐厅吗", "帮我找一家安静的咖啡店")),
        _cases_for("dish_recommendation", ("今天晚饭吃什么菜", "推荐一道下饭菜", "有什么好吃的面条", "想吃低脂餐，有什么推荐", "推荐几道川菜", "两个人点什么菜合适", "有什么好吃的甜品", "早餐吃什么比较好")),
        _cases_for("restaurant_info", ("这家店几点关门", "餐厅地址在哪里", "这家店电话多少", "人均消费大概多少钱", "店里有包间吗", "这家餐厅支持停车吗", "这家店的菜单在哪里", "这家店需要预约吗")),
        _cases_for("review_query", ("这家店评分多少", "这家餐厅口碑怎么样", "大家对这家店评价好吗", "有没有真实食客评价", "这家店值得去吗", "这道菜好评多不多", "这家店差评多吗", "帮我看看这家店的评价")),
        _cases_for("order", ("我的订单到哪了", "帮我查昨天的订单", "订单为什么还没送到", "配送员到哪里了", "订单可以取消吗", "我想修改收货地址", "订单显示已送达但我没收到", "帮我看看订单状态")),
        _cases_for("coupon", ("优惠券怎么使用", "现在有什么满减活动", "这家店支持团购吗", "会员积分怎么兑换", "哪里可以领优惠券", "新人有什么优惠", "平台有什么折扣", "这笔订单能用优惠券吗")),
        _cases_for("refund_after_sale", ("外卖洒了怎么退款", "我要申请退款", "餐品少了一份怎么办", "收到的餐品坏了", "订单如何申请售后", "商家做错菜怎么处理", "餐品凉了可以退款吗", "退款申请在哪里提交")),
        _cases_for("complaint", ("我要投诉骑手态度差", "怎么投诉这家商户", "我要投诉平台客服", "商家服务态度很差", "骑手没有送到家我想投诉", "投诉配送超时", "我要投诉商家虚假宣传", "如何对骑手进行投诉")),
        _cases_for("faq", ("平台支持开发票吗", "怎么修改账号信息", "配送费是怎么计算的", "平台的配送范围是什么", "如何联系在线客服", "外卖平台有哪些服务", "退款规则是什么", "如何绑定收货地址")),
        _cases_for("out_of_scope", ("帮我修电脑", "写一首诗给我", "解释一下量子力学", "帮我制定学习计划", "现在几点了", "帮我翻译这句话", "推荐一本小说", "帮我写一段代码")),
    ),
    (),
)

# 边界集专门验证问候与业务请求同时出现时，业务意图优先。
BOUNDARY_CASES: tuple[EvaluationCase, ...] = (
    {"query": "你好，帮我推荐一家川菜馆", "expected": "restaurant_recommendation"},
    {"query": "嗨，帮我查一下订单", "expected": "order"},
    {"query": "您好，餐品洒了怎么退款", "expected": "refund_after_sale"},
    {"query": "你好，这家店评价怎么样", "expected": "review_query"},
)

EVALUATION_CASES: tuple[EvaluationCase, ...] = CORE_CASES + BOUNDARY_CASES


def _percentile(values: list[float], percentile: float) -> float:
    """使用最近秩法计算百分位耗时，避免引入额外数值依赖。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile * len(ordered)))
    return ordered[rank - 1]


def calculate_metrics(rows: list[dict[str, Any]], high_confidence: float = 0.85) -> dict[str, Any]:
    """从逐条结果计算准确率、分类指标和三层架构运行指标。"""
    total = len(rows)
    correct = sum(row["expected"] == row["predicted"] for row in rows)
    confusion: dict[str, dict[str, int]] = {
        intent: {candidate: 0 for candidate in INTENT_NAMES}
        for intent in INTENT_NAMES
    }
    for row in rows:
        expected = row["expected"]
        predicted = row["predicted"]
        confusion.setdefault(expected, {}).setdefault(predicted, 0)
        confusion[expected][predicted] += 1

    per_intent: dict[str, dict[str, float | int]] = {}
    for intent in INTENT_NAMES:
        true_positive = confusion[intent].get(intent, 0)
        predicted_count = sum(confusion[expected].get(intent, 0) for expected in confusion)
        support = sum(confusion[intent].values())
        per_intent[intent] = {
            "precision": true_positive / predicted_count if predicted_count else 0.0,
            "recall": true_positive / support if support else 0.0,
            "support": support,
        }

    latencies = [float(row.get("latency_ms", 0)) for row in rows]
    model_rows = [row for row in rows if row.get("source") != "local_rule"]
    fallback_rows = [
        row for row in rows if row.get("source") in {"router_fallback", "fallback"}
    ]
    return {
        "total": total,
        "accuracy": correct / total if total else 0.0,
        "per_intent": per_intent,
        "confusion_matrix": confusion,
        "avg_latency_ms": sum(latencies) / total if total else 0.0,
        "p95_latency_ms": _percentile(latencies, 0.95),
        "local_rule_hit_rate": sum(row.get("source") == "local_rule" for row in rows) / total if total else 0.0,
        "decision_model_acceptance_rate": sum(row.get("source") == "decision_model" for row in rows) / len(model_rows) if model_rows else 0.0,
        "fallback_call_rate": len(fallback_rows) / total if total else 0.0,
        "out_of_scope_rate": sum(row.get("predicted") == "out_of_scope" for row in rows) / total if total else 0.0,
        "high_confidence_errors": sum(
            row.get("expected") != row.get("predicted")
            and float(row.get("confidence", 0.0)) >= high_confidence
            for row in rows
        ),
        "template_versions": sorted({row.get("template_version", "") for row in rows}),
    }


def evaluate(orchestrator: Any, cases: tuple[EvaluationCase, ...] = EVALUATION_CASES) -> list[dict[str, Any]]:
    """调用编排器完成评测，并保存每条样本的可审计字段。"""
    rows: list[dict[str, Any]] = []
    for index, case in enumerate(cases, start=1):
        started_at = time.perf_counter()
        decision: IntentDecision = orchestrator.decide(
            case["query"],
            trace_id=f"eval-{index:03d}",
        )
        measured_latency = max(0, int((time.perf_counter() - started_at) * 1000))
        rows.append(
            {
                "query": case["query"],
                "expected": case["expected"],
                "predicted": decision.intent,
                "confidence": decision.confidence,
                "latency_ms": measured_latency,
                "source": decision.source,
                "template_version": decision.template_version,
                "correct": decision.intent == case["expected"],
                "fallback_reason": decision.fallback_reason,
                "audit_error": decision.audit_error,
            }
        )
    return rows


def _print_summary(name: str, metrics: dict[str, Any]) -> None:
    """以便于人工查看的格式打印一组评测汇总。"""
    print(f"[{name}] 样本数: {metrics['total']}")
    print(f"准确率: {metrics['accuracy']:.2%}")
    print(f"平均耗时: {metrics['avg_latency_ms']:.2f} ms，P95: {metrics['p95_latency_ms']:.2f} ms")
    print(f"本地命中率: {metrics['local_rule_hit_rate']:.2%}")
    print(f"第二层接受率: {metrics['decision_model_acceptance_rate']:.2%}")
    print(f"第三层调用率: {metrics['fallback_call_rate']:.2%}")
    print(f"out_of_scope 比例: {metrics['out_of_scope_rate']:.2%}")
    print(f"高置信度错误数: {metrics['high_confidence_errors']}")
    print(f"模板版本: {', '.join(metrics['template_versions'])}")


def main() -> None:
    """加载生产编排器，运行核心集和全集并写出脱敏报告。"""
    parser = argparse.ArgumentParser(description="评测三层细粒度意图识别架构")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "tests" / "results" / "intent_architecture_results.json")
    args = parser.parse_args()

    # 只有显式运行评测脚本时才构造真实模型和数据库连接，导入本模块不会联网。
    from node.base_node.intentRouterNode import _build_orchestrator

    # 评测关注分类和模型耗时，审计库单独验证；使用内存替身避免 MySQL 不可用时阻塞 100 条样本。
    rows = evaluate(_build_orchestrator(audit_repository=NullAuditRepository()))
    core_count = len(CORE_CASES)
    report = {
        "dataset": {"core_count": core_count, "boundary_count": len(BOUNDARY_CASES), "total_count": len(EVALUATION_CASES)},
        "core_metrics": calculate_metrics(rows[:core_count]),
        "all_metrics": calculate_metrics(rows),
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    _print_summary("核心 96 条", report["core_metrics"])
    _print_summary("全集 100 条", report["all_metrics"])
    print(f"结果文件: {args.output}")


if __name__ == "__main__":
    main()
