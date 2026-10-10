"""DAG LangGraph 节点测试。

本模块用可控 Planner、注册表和 Executor 验证节点层只负责编排、状态序列化和稳定错误
处理，不需要真实模型、MySQL 或后端工具即可覆盖重试和确认分支。
"""

from __future__ import annotations

import asyncio

from dag.models import DAGGoal, DAGExecutionResult, DAGPlan, DAGTask, DAGTaskResult
from dag.tool_registry import ToolRegistry
from node.base_node import dagExecutorNode, dagPlannerNode


def _task(task_id: str, tool: str = "top_menu") -> DAGTask:
    """构造满足默认工具注册表约束的最小 DAG 任务。"""
    return DAGTask(
        task_id=task_id,
        goal_ids=("synthetic-goal",),
        intent="store_recommendation",
        tool=tool,
        arguments={},
    )


def _plan(task: DAGTask | None = None) -> DAGPlan:
    """构造由服务端持有 Planner 元数据的测试计划。"""
    # 结构测试使用明确的合成目标关联，保留原调度、异常与确认验收条件。
    return DAGPlan(
        goals=(DAGGoal("synthetic-goal", "合成调度目标", "合成测试输入", "planned"),),
        plan_id="plan-node-001",
        planner_model="test-planner",
        planner_version="test-v1",
        tasks=(task or _task("menu"),),
    )


class FakePlanner:
    """按调用次数返回计划，记录校验反馈以验证单次重试策略。"""

    def __init__(self, plans: list[DAGPlan]) -> None:
        self.plans = plans
        self.calls: list[tuple[object, tuple[str, ...]]] = []

    async def plan(self, request, retry_feedback: tuple[str, ...] = ()) -> DAGPlan:
        """返回预设计划，并保留每次调用获得的稳定错误码。"""
        self.calls.append((request, retry_feedback))
        return self.plans[len(self.calls) - 1]


class FakeExecutor:
    """返回指定执行结果，避免节点测试实际调用后端工具。"""

    def __init__(self, result: DAGExecutionResult) -> None:
        self.result = result
        self.calls: list[tuple[DAGPlan, frozenset[str]]] = []

    async def execute(self, plan, registry, confirmed_task_ids=frozenset()):
        """记录反序列化后的计划和确认集合。"""
        self.calls.append((plan, confirmed_task_ids))
        return self.result


def test_planner_node_first_invalid_plan_retries_once_then_serializes(monkeypatch):
    """首次校验失败时必须把稳定码反馈给 Planner，第二次成功后才写入计划。"""
    invalid = _plan(_task("bad", "unknown_tool"))
    valid = _plan()
    planner = FakePlanner([invalid, valid])
    monkeypatch.setattr(dagPlannerNode, "_get_planner", lambda: planner)
    monkeypatch.setattr(dagPlannerNode, "_get_registry", ToolRegistry)

    update = dagPlannerNode.dag_planner_node(
        {
            "query": "先看热门菜，再给我推荐",
            "fine_intent": "composite",
            "intent_trace_id": "trace-dag-node-001",
        }
    )

    assert update["dag_plan_valid"] is True
    assert update["dag_planner_attempts"] == 2
    assert update["dag_plan"]["plan_id"] == "plan-node-001"
    assert planner.calls[0][1] == ()
    assert planner.calls[1][1] == ("unknown_tool",)


def test_planner_node_second_invalid_plan_returns_controlled_error(monkeypatch):
    """连续两次校验失败只写 dag_error，不能偷偷降级成 out_of_scope。"""
    invalid = _plan(_task("bad", "unknown_tool"))
    monkeypatch.setattr(dagPlannerNode, "_get_planner", lambda: FakePlanner([invalid, invalid]))
    monkeypatch.setattr(dagPlannerNode, "_get_registry", ToolRegistry)

    update = dagPlannerNode.dag_planner_node(
        {
            "query": "先查订单，再申请退款",
            "fine_intent": "composite",
            "intent_trace_id": "trace-dag-node-002",
        }
    )

    assert update["dag_plan_valid"] is False
    assert update["dag_planner_attempts"] == 2
    assert update["dag_error"] == "dag_plan_validation_failed:unknown_tool"
    assert "fine_intent" not in update


def test_executor_node_serializes_waiting_confirmation_result(monkeypatch):
    """等待确认时节点不得丢失计划 ID、任务状态和确认集合。"""
    execution_result = DAGExecutionResult(
        plan_id="plan-node-001",
        status="waiting_confirmation",
        task_results={
            "refund": DAGTaskResult(
                task_id="refund",
                status="waiting_confirmation",
                error_code="confirmation_required",
            )
        },
    )
    executor = FakeExecutor(execution_result)
    monkeypatch.setattr(dagExecutorNode, "_get_executor", lambda: executor)
    monkeypatch.setattr(dagExecutorNode, "_get_registry", ToolRegistry)

    update = dagExecutorNode.dag_executor_node(
        {
            "dag_plan_valid": True,
            "dag_plan": dagPlannerNode.serialize_plan(_plan()),
            "dag_confirmed_task_ids": ("refund",),
            "intent_trace_id": "trace-dag-node-003",
        }
    )

    assert update["dag_execution_result"]["status"] == "waiting_confirmation"
    assert update["dag_execution_result"]["task_results"]["refund"]["error_code"] == "confirmation_required"
    assert executor.calls[0][1] == frozenset({"refund"})


def test_executor_node_converts_unexpected_error_to_controlled_failure(monkeypatch):
    """Executor 节点异常不得向 LangGraph 泄漏堆栈，而应进入受控失败分支。"""
    class ExplodingExecutor:
        """模拟执行器内部异常。"""

        async def execute(self, plan, registry, confirmed_task_ids=frozenset()):
            """抛出非业务异常，验证节点边界。"""
            raise RuntimeError("unexpected")

    monkeypatch.setattr(dagExecutorNode, "_get_executor", ExplodingExecutor)
    monkeypatch.setattr(dagExecutorNode, "_get_registry", ToolRegistry)

    update = dagExecutorNode.dag_executor_node(
        {"dag_plan_valid": True, "dag_plan": dagPlannerNode.serialize_plan(_plan())}
    )

    assert update["dag_error"] == "dag_executor_error"
    assert update["dag_execution_result"]["status"] == "failed"


def test_executor_node_rejects_unvalidated_serialized_plan(monkeypatch):
    """Executor 节点只能消费 Planner 节点标记为有效的计划。"""
    update = dagExecutorNode.dag_executor_node(
        {"dag_plan_valid": False, "dag_plan": dagPlannerNode.serialize_plan(_plan())}
    )

    assert update["dag_error"] == "dag_plan_not_validated"
    assert update["dag_execution_result"]["status"] == "failed"
