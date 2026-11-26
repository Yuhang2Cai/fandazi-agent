"""运行第一层精准规则的离线影子评测并输出可审计 JSON 结果。

评测只调用本地清洗器和只读规则索引，不访问模型、数据库或后端工具。它用于验证规则
命中正确性以及近似、否定、复合和有损输入不会被第一层错误终结。
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from intent.local_rules import LocalRuleClassifier


def _percentile(values: list[float], percentile: float) -> float:
    """使用最近秩法计算耗时分位数，避免额外数值库影响评测可移植性。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * percentile) - 1)]


def load_cases(path: Path) -> list[dict[str, Any]]:
    """读取并校验影子样例结构，保证所有预期值都能被明确解释。"""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("cases"), list):
        raise ValueError("第一层影子评测数据必须包含 cases 列表")
    cases = raw["cases"]
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("query"), str):
            raise ValueError("第一层影子评测样例必须包含文本 query")
    return cases


def calculate_metrics(rows: list[dict[str, Any]], rule_load_error: str | None = None) -> dict[str, Any]:
    """从逐条影子结果计算命中率、准确率、误终结和清洗事件分布。"""
    total = len(rows)
    hits = [row for row in rows if row["actual_local_intent"] is not None]
    correct_hits = [row for row in hits if row["matched_expected"]]
    event_counts = Counter(event for row in rows for event in row["cleaning_events"])
    latencies = [row["latency_ms"] for row in rows]
    return {
        "sample_count": total,
        "local_hit_count": len(hits),
        "local_hit_rate": len(hits) / total if total else 0.0,
        "local_hit_accuracy": len(correct_hits) / len(hits) if hits else 0.0,
        "case_outcome_accuracy": sum(row["matched_expected"] for row in rows) / total if total else 0.0,
        "complex_mis_terminations": sum(
            row["group"] == "composite" and row["actual_local_intent"] is not None
            for row in rows
        ),
        "lossy_local_terminations": sum(
            row["group"] == "lossy" and row["actual_local_intent"] is not None
            for row in rows
        ),
        "normalization_conflicts": 0 if rule_load_error is None else 1,
        "rule_load_error": rule_load_error,
        "cleaning_event_distribution": dict(sorted(event_counts.items())),
        "p50_latency_ms": _percentile(latencies, 0.5),
        "p95_latency_ms": _percentile(latencies, 0.95),
    }


def evaluate(cases: list[dict[str, Any]], classifier: LocalRuleClassifier) -> list[dict[str, Any]]:
    """逐条运行本地规则，并保留足以复核结果的脱敏观测字段。"""
    rows: list[dict[str, Any]] = []
    for case in cases:
        started_at = time.perf_counter()
        decision = classifier.classify(case["query"])
        latency_ms = (time.perf_counter() - started_at) * 1000
        actual = decision.intent if decision is not None else None
        expected = case.get("expected_local_intent")
        rows.append(
            {
                "id": case.get("id", ""),
                "group": case.get("group", ""),
                "expected_local_intent": expected,
                "actual_local_intent": actual,
                "matched_expected": actual == expected,
                "cleaning_events": list(decision.cleaning_events) if decision else [],
                "failure_reason": None if decision else classifier.last_failure_reason,
                "latency_ms": round(latency_ms, 4),
            }
        )
    return rows


def main() -> None:
    """执行影子评测并写出实际测量的 JSON 结果文件。"""
    parser = argparse.ArgumentParser(description="运行第一层精准规则影子评测")
    parser.add_argument(
        "--cases",
        type=Path,
        default=PROJECT_ROOT / "tests" / "data" / "local_exact_shadow_cases.yaml",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "tests" / "results" / "local_exact_shadow.json",
    )
    args = parser.parse_args()

    classifier = LocalRuleClassifier()
    cases = load_cases(args.cases)
    rows = evaluate(cases, classifier)
    # 规则可用性是实例级状态，不能根据最后一条样例的未命中原因倒推。
    rule_error = None if classifier.available else "local_rule_unavailable"
    report = {
        "evaluation": "local_exact_shadow",
        "measurement_status": "completed_offline",
        "dataset_path": str(args.cases.relative_to(PROJECT_ROOT)),
        "metrics": calculate_metrics(rows, rule_error),
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
    print(f"结果文件: {args.output}")


if __name__ == "__main__":
    main()
