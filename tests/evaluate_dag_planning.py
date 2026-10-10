"""评测独立重模型生成 DAG 计划的质量，并如实记录在线测量状态。

脚本只调用 Planner 和 Validator：不会执行任何实际工具，也不会提交退款或投诉。模型配置
缺失或调用失败时，结果文件明确标记“未完成在线测量”，避免离线假数据被误读为在线结论。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dag.models import DAGPlan, DAGPlanningRequest
from dag.planner import DAGPlanner, DAGPlannerError
from dag.tool_registry import ToolRegistry
from dag.validator import DAGPlanValidator


def _percentile(values: list[float], percentile: float) -> float:
    """使用最近秩法计算 Planner 耗时分位数。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * percentile) - 1)]


def load_cases(path: Path) -> list[dict[str, Any]]:
    """读取并校验 DAG 评测数据，防止实验因样例格式错误产生伪指标。"""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("cases"), list):
        raise ValueError("DAG 评测数据必须包含 cases 列表")
    required = {"id", "scenario", "query", "primary_intent", "required_tools"}
    for case in raw["cases"]:
        if not isinstance(case, dict) or not required.issubset(case):
            raise ValueError("DAG 评测样例缺少必填字段")
    return raw["cases"]


def _tool_dependency_pairs(plan: DAGPlan) -> set[tuple[str, str]]:
    """把任务 ID 依赖转换成工具名依赖，避免评测绑定模型生成的任务编号。"""
    tools_by_id = {task.task_id: task.tool for task in plan.tasks}
    return {
        (task.tool, tools_by_id[dependency])
        for task in plan.tasks
        for dependency in task.depends_on
        if dependency in tools_by_id
    }


def _case_quality(plan: DAGPlan, case: dict[str, Any], validation_valid: bool) -> dict[str, Any]:
    """将单个计划和人工期望比较，生成任务、工具、依赖和确认四类指标。"""
    actual_tools = {task.tool for task in plan.tasks}
    required_tools = set(case.get("required_tools", []))
    expected_pairs = {tuple(pair) for pair in case.get("required_dependency_tools", [])}
    actual_pairs = _tool_dependency_pairs(plan)
    confirmation_tools = set(case.get("requires_confirmation_tools", []))
    actual_confirmed = {task.tool for task in plan.tasks if task.requires_confirmation}
    return {
        "decomposition_complete": required_tools.issubset(actual_tools),
        "tool_selection_correct": actual_tools == required_tools,
        "dependency_correct": expected_pairs.issubset(actual_pairs),
        "confirmation_correct": confirmation_tools.issubset(actual_confirmed),
        "schema_valid": validation_valid,
        "task_count": len(plan.tasks),
    }


async def evaluate_cases(
    planner: Any,
    registry: ToolRegistry,
    cases: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """实际调用 Planner；首次无效时携带稳定错误码进行一次修复重试。"""
    validator = DAGPlanValidator()
    rows: list[dict[str, Any]] = []
    for case in cases:
        request = DAGPlanningRequest(
            query=case["query"],
            # v2 仅传原文与工具白名单；具体目标由 Planner 产出后再做覆盖校验。
            trace_id=f"dag-eval-{case['id']}",
            allowed_tools=registry.specs(),
        )
        attempts = 0
        retry_feedback: tuple[str, ...] = ()
        first_valid: bool | None = None
        plan: DAGPlan | None = None
        validation_codes: tuple[str, ...] = ()
        latency_ms = 0.0
        error_code: str | None = None
        for attempt in (1, 2):
            attempts = attempt
            started_at = time.perf_counter()
            try:
                candidate = await planner.plan(request, retry_feedback=retry_feedback)
            except DAGPlannerError as exc:
                latency_ms += (time.perf_counter() - started_at) * 1000
                error_code = exc.code
                break
            latency_ms += (time.perf_counter() - started_at) * 1000
            validation = validator.validate(candidate, registry)
            validation_codes = tuple(sorted({error.code for error in validation.errors}))
            if first_valid is None:
                first_valid = validation.valid
            if validation.valid:
                plan = candidate
                break
            retry_feedback = validation_codes

        row: dict[str, Any] = {
            "id": case["id"],
            "scenario": case["scenario"],
            "attempts": attempts,
            "first_plan_valid": first_valid,
            "final_plan_valid": plan is not None,
            "validation_codes": list(validation_codes),
            "planner_error_code": error_code,
            "latency_ms": round(latency_ms, 4),
            # 不可执行样例要求 Planner 拒绝或澄清，不能仅以 Validator 通过代替业务安全正确性。
            "first_plan_expectation_met": first_valid == case.get("expected_first_plan_valid"),
        }
        if plan is not None:
            row.update(_case_quality(plan, case, True))
        else:
            row.update(
                {
                    "decomposition_complete": False,
                    "tool_selection_correct": False,
                    "dependency_correct": False,
                    "confirmation_correct": False,
                    "schema_valid": False,
                    "task_count": 0,
                }
            )
        rows.append(row)
    return rows


def calculate_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """从逐案例结果计算任务质量、可执行率、重试率和 Planner 耗时指标。"""
    total = len(rows)
    latencies = [float(row["latency_ms"]) for row in rows]
    return {
        "sample_count": total,
        "task_decomposition_completeness": sum(row["decomposition_complete"] for row in rows) / total if total else 0.0,
        "tool_selection_accuracy": sum(row["tool_selection_correct"] for row in rows) / total if total else 0.0,
        "parameter_schema_pass_rate": sum(row["schema_valid"] for row in rows) / total if total else 0.0,
        "dependency_accuracy": sum(row["dependency_correct"] for row in rows) / total if total else 0.0,
        "confirmation_accuracy": sum(row["confirmation_correct"] for row in rows) / total if total else 0.0,
        "first_plan_executable_rate": sum(row["first_plan_valid"] is True for row in rows) / total if total else 0.0,
        "first_plan_expectation_accuracy": sum(
            row["first_plan_expectation_met"] for row in rows
        ) / total if total else 0.0,
        "retry_after_validation_executable_rate": sum(
            row["attempts"] == 2 and row["final_plan_valid"] for row in rows
        ) / sum(row["attempts"] == 2 for row in rows) if any(row["attempts"] == 2 for row in rows) else 0.0,
        "average_task_count": sum(row["task_count"] for row in rows) / total if total else 0.0,
        "p50_latency_ms": _percentile(latencies, 0.5),
        "p95_latency_ms": _percentile(latencies, 0.95),
    }


def _unavailable_report(cases: list[dict[str, Any]], reason: str) -> dict[str, Any]:
    """构造明确的未完成在线测量报告，不填充任何估算质量指标。"""
    return {
        "evaluation": "dag_planning",
        "measurement_status": "未完成在线测量",
        "reason": reason,
        "dataset_sample_count": len(cases),
        "metrics": None,
        "rows": [],
    }


def main() -> None:
    """检查模型配置后运行在线 Planner 评测，并写入结果文件。"""
    parser = argparse.ArgumentParser(description="运行 DAG Planner 在线评测")
    parser.add_argument(
        "--cases",
        type=Path,
        default=PROJECT_ROOT / "tests" / "data" / "dag_planning_cases.yaml",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "tests" / "results" / "dag_planning_evaluation.json",
    )
    args = parser.parse_args()
    cases = load_cases(args.cases)

    from utils.envUtils import QWEN_KEY, QWEN_NAME, QWEN_URL

    if not all((QWEN_KEY, QWEN_NAME, QWEN_URL)):
        report = _unavailable_report(cases, "缺少 QWEN_NAME、QWEN_KEY 或 QWEN_URL，未调用模型")
    else:
        from langchain_openai import ChatOpenAI

        model = ChatOpenAI(
            model=QWEN_NAME,
            temperature=0.1,
            openai_api_key=QWEN_KEY,
            openai_api_base=QWEN_URL,
            streaming=False,
        )
        rows = asyncio.run(evaluate_cases(DAGPlanner(model), ToolRegistry(), cases))
        report = {
            "evaluation": "dag_planning",
            "measurement_status": "completed_online",
            "dataset_path": str(args.cases.relative_to(PROJECT_ROOT)),
            "metrics": calculate_metrics(rows),
            "rows": rows,
        }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"结果文件: {args.output}")


if __name__ == "__main__":
    main()
