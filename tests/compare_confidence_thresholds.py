"""比较不同决策模型置信度阈值对准确率和回退率的影响。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from node.base_node.intentRouterNode import _build_orchestrator
from tests.evaluate_intent_architecture import (
    EVALUATION_CASES,
    NullAuditRepository,
    calculate_metrics,
    evaluate,
)


def run_experiment(thresholds: tuple[float, ...]) -> dict[str, dict]:
    """使用完全相同的 100 条样本依次运行多个阈值实验组。"""
    reports: dict[str, dict] = {}
    for threshold in thresholds:
        # 每组都重新创建编排器，只替换第二层置信度阈值，避免前一组状态影响后一组。
        orchestrator = _build_orchestrator(
            audit_repository=NullAuditRepository(),
            confidence_threshold=threshold,
        )
        rows = evaluate(orchestrator, EVALUATION_CASES)
        reports[f"{threshold:.2f}"] = {
            "threshold": threshold,
            "metrics": calculate_metrics(rows),
        }
    return reports


def main() -> None:
    """运行 0.70、0.80 和 0.85 三组实验并保存对比结果。"""
    parser = argparse.ArgumentParser(description="比较三组意图置信度阈值")
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "tests" / "results" / "confidence_threshold_comparison.json",
    )
    args = parser.parse_args()

    reports = run_experiment((0.70, 0.80, 0.85))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(
            {
                "dataset_size": len(EVALUATION_CASES),
                "experiments": reports,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("阈值 | 准确率 | 平均耗时(ms) | P95(ms) | 第二层接受率 | 第三层调用率 | 高置信度错误")
    for key, report in reports.items():
        metrics = report["metrics"]
        print(
            f"{key} | {metrics['accuracy']:.2%} | "
            f"{metrics['avg_latency_ms']:.2f} | {metrics['p95_latency_ms']:.2f} | "
            f"{metrics['decision_model_acceptance_rate']:.2%} | "
            f"{metrics['fallback_call_rate']:.2%} | "
            f"{metrics['high_confidence_errors']}"
        )
    print(f"结果文件: {args.output}")


if __name__ == "__main__":
    main()
