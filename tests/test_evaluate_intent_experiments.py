"""验证第一层影子评测和 DAG Planner 评测的指标计算。"""

# 仅迁移当前 Validator 消费的合成单测标签；历史评测脚本、数据集与结果不改写。

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

from dag.models import DAGGoal, DAGPlan, DAGTask
from dag.tool_registry import ToolRegistry


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_script_module(filename: str):
    """按文件路径加载评测脚本，避免 tests 目录是否为包影响测试。"""
    path = PROJECT_ROOT / "tests" / filename
    spec = importlib.util.spec_from_file_location(filename.removesuffix(".py"), path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载评测脚本：{filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_local_shadow_metrics_detects_mis_termination_and_lossy_leak():
    """第一层指标必须分别统计复合误终结和有损输入误终结。"""
    module = _load_script_module("evaluate_local_exact_shadow.py")
    rows = [
        {"group": "exact_match", "actual_local_intent": "greeting", "matched_expected": True, "cleaning_events": ["removed_emoji"], "latency_ms": 1.0},
        {"group": "composite", "actual_local_intent": "greeting", "matched_expected": False, "cleaning_events": [], "latency_ms": 2.0},
        {"group": "lossy", "actual_local_intent": None, "matched_expected": True, "cleaning_events": ["detected_valid_url"], "latency_ms": 3.0},
    ]

    metrics = module.calculate_metrics(rows)

    assert metrics["local_hit_rate"] == 2 / 3
    assert metrics["local_hit_accuracy"] == 1 / 2
    assert metrics["complex_mis_terminations"] == 1
    assert metrics["lossy_local_terminations"] == 0
    assert metrics["cleaning_event_distribution"]["removed_emoji"] == 1


def test_dag_metrics_calculates_retry_rate_without_dividing_by_zero():
    """DAG 指标应准确处理首次可执行、重试成功和没有重试样本的边界。"""
    module = _load_script_module("evaluate_dag_planning.py")
    rows = [
        {"decomposition_complete": True, "tool_selection_correct": True, "schema_valid": True, "dependency_correct": True, "confirmation_correct": True, "first_plan_valid": True, "first_plan_expectation_met": True, "final_plan_valid": True, "attempts": 1, "task_count": 2, "latency_ms": 10.0},
        {"decomposition_complete": True, "tool_selection_correct": False, "schema_valid": True, "dependency_correct": True, "confirmation_correct": True, "first_plan_valid": False, "first_plan_expectation_met": False, "final_plan_valid": True, "attempts": 2, "task_count": 3, "latency_ms": 20.0},
    ]

    metrics = module.calculate_metrics(rows)

    assert metrics["first_plan_executable_rate"] == 0.5
    assert metrics["first_plan_expectation_accuracy"] == 0.5
    assert metrics["retry_after_validation_executable_rate"] == 1.0
    assert metrics["average_task_count"] == 2.5
    assert metrics["p95_latency_ms"] == 20.0


def test_dag_evaluation_retries_with_validator_error_code():
    """首次计划不可执行时，评测器应把稳定校验码传给第二次规划调用。"""
    module = _load_script_module("evaluate_dag_planning.py")

    class FakePlanner:
        """先返回未知工具计划，再返回可执行计划。"""

        def __init__(self):
            self.feedback: list[tuple[str, ...]] = []

        async def plan(self, request, retry_feedback=()):
            """记录反馈并按调用次数构造测试计划。"""
            self.feedback.append(retry_feedback)
            tool = "unknown_tool" if len(self.feedback) == 1 else "top_menu"
            return DAGPlan(
                plan_id=f"plan-{len(self.feedback)}",
                planner_model="fake",
                planner_version="fake-v1",
                # 新版校验器要求每个任务绑定从用户原文拆出的目标；首轮只因未知工具失败。
                goals=(DAGGoal("goal-1", "查询合成团购门店数据", "查询合成团购门店数据", "planned"),),
                tasks=(DAGTask("task", "store_recommendation", tool, {}, goal_ids=("goal-1",)),),
            )

    planner = FakePlanner()
    # top_menu 在此仅为注册表中的合成只读替身，不表示团购业务会使用旧菜品工具。
    cases = [{"id": "retry", "scenario": "serial", "query": "查询合成团购门店数据", "primary_intent": "store_recommendation", "required_tools": ["top_menu"], "required_dependency_tools": [], "requires_confirmation_tools": []}]
    rows = asyncio.run(module.evaluate_cases(planner, ToolRegistry(), cases))

    assert rows[0]["final_plan_valid"] is True
    assert planner.feedback == [(), ("unknown_tool",)]
