"""DAG Executor 测试。

测试通过可控的异步假工具验证依赖串行、同层并发、引用解析、失败传播和确认阻断，
防止执行器在真实后端接入后出现顺序错误或高风险工具误调用。
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Mapping

import pytest

from dag.executor import DAGExecutor
from dag.models import DAGGoal, DAGPlan, DAGTask
from dag.tool_registry import ToolRegistry


class RecordingTool:
    """记录调用参数和时间，并执行测试用例指定的异步行为。"""

    def __init__(self, handler):
        self.calls: list[dict[str, object]] = []
        self.handler = handler

    async def invoke(self, arguments: Mapping[str, object]):
        """记录调用后转交给测试行为，模拟统一工具适配器。"""
        self.calls.append(dict(arguments))
        return await self.handler(arguments)


def _task(
    task_id: str,
    tool: str = "top_menu",
    arguments: dict[str, object] | None = None,
    depends_on: tuple[str, ...] = (),
    requires_confirmation: bool = False,
) -> DAGTask:
    """构造带有统一意图的测试任务。"""
    return DAGTask(
        task_id=task_id,
        goal_ids=("synthetic-goal",),
        intent="store_recommendation",
        tool=tool,
        arguments=arguments or {},
        depends_on=depends_on,
        requires_confirmation=requires_confirmation,
    )


def _plan(*tasks: DAGTask) -> DAGPlan:
    """构造测试计划，固定 Planner 元数据以突出执行行为。"""
    # 结构测试使用明确的合成目标关联，保留原调度、异常与确认验收条件。
    return DAGPlan(
        goals=(DAGGoal("synthetic-goal", "合成调度目标", "合成测试输入", "planned"),),
        plan_id="executor-test-plan",
        planner_model="test-model",
        planner_version="test-v1",
        tasks=tuple(tasks),
    )


def _registry(bindings: Mapping[str, RecordingTool]) -> ToolRegistry:
    """把测试假工具绑定到项目默认工具白名单。"""
    return ToolRegistry(bindings=bindings)


def _run(coroutine):
    """使用标准库事件循环运行异步测试，避免额外依赖 pytest-asyncio。"""
    return asyncio.run(coroutine)


def test依赖节点按顺序执行并解析已完成结果引用():
    """后继任务必须等待前置任务完成，并可读取前置输出中的字段。"""
    order: list[str] = []

    async def source(arguments):
        order.append("source")
        return {"value": "川菜"}

    async def consumer(arguments):
        order.append("consumer")
        return {"query": arguments["query"]}

    source_tool = RecordingTool(source)
    consumer_tool = RecordingTool(consumer)
    result = _run(DAGExecutor().execute(
        _plan(
            _task("source"),
            _task(
                "consumer",
                "rag_search",
                {"query": "${source.value}"},
                depends_on=("source",),
            ),
        ),
        _registry({"top_menu": source_tool, "rag_search": consumer_tool}),
    ))

    assert result.status == "completed"
    assert order == ["source", "consumer"]
    assert consumer_tool.calls == [{"query": "川菜"}]


def test同层节点并发执行():
    """无依赖的同层任务应通过并发调度降低总耗时。"""
    started: list[float] = []

    async def slow_tool(arguments):
        started.append(time.perf_counter())
        await asyncio.sleep(0.05)
        return {"ok": True}

    first = RecordingTool(slow_tool)
    second = RecordingTool(slow_tool)
    started_at = time.perf_counter()
    result = _run(DAGExecutor().execute(
        _plan(_task("first"), _task("second")),
        _registry({"top_menu": first, "rag_search": second}),
    ))
    elapsed = time.perf_counter() - started_at

    assert result.status == "completed"
    assert len(started) == 2
    # 两个任务并发时总耗时接近一次睡眠，而不是两次累加。
    assert elapsed < 0.09


def test失败节点阻止后继但不阻止无关任务():
    """前置失败的后继节点标记 blocked，同时不误伤独立分支。"""
    independent = RecordingTool(lambda arguments: _completed_value("independent"))

    async def fail(arguments):
        raise RuntimeError("后端暂时不可用")

    failed = RecordingTool(fail)
    dependent = RecordingTool(lambda arguments: _completed_value("dependent"))
    result = _run(DAGExecutor().execute(
        _plan(
            _task("failed"),
            _task("dependent", "rag_search", {"query": "火锅"}, ("failed",)),
            _task("independent", "rag_search", {"query": "川菜"}),
        ),
        _registry(
            {
                "top_menu": failed,
                "rag_search": independent,
            }
        ),
    ))

    assert result.status == "failed"
    assert result.task_results["failed"].status == "failed"
    assert result.task_results["failed"].error_code == "tool_execution_failed"
    assert result.task_results["dependent"].status == "blocked"
    assert result.task_results["dependent"].error_code == "dependency_failed"
    assert result.task_results["independent"].status == "completed"
    assert dependent.calls == []


def test高风险任务未确认时等待且不调用工具():
    """缺少确认时只返回 waiting_confirmation，不触发退款工具。"""
    refund = RecordingTool(lambda arguments: _completed_value("refund"))
    result = _run(DAGExecutor().execute(
        _plan(
            _task(
                "refund",
                "submit_refund_request",
                {"order_id": "order-001"},
                requires_confirmation=True,
            )
        ),
        _registry({"submit_refund_request": refund}),
    ))

    assert result.status == "waiting_confirmation"
    assert result.task_results["refund"].status == "waiting_confirmation"
    assert result.task_results["refund"].error_code == "confirmation_required"
    assert refund.calls == []


def test已确认的高风险任务可以执行():
    """确认集合包含任务编号后，高风险工具才进入正常调用流程。"""
    refund = RecordingTool(lambda arguments: _completed_value("refund"))
    result = _run(DAGExecutor().execute(
        _plan(
            _task(
                "refund",
                "submit_refund_request",
                {"order_id": "order-001"},
                requires_confirmation=True,
            )
        ),
        _registry({"submit_refund_request": refund}),
        confirmed_task_ids=frozenset({"refund"}),
    ))

    assert result.status == "completed"
    assert result.task_results["refund"].status == "completed"
    assert len(refund.calls) == 1


@pytest.mark.parametrize(
    ("mode", "expected_code"),
    [("timeout", "tool_timeout"), ("unserializable", "invalid_tool_result")],
)
def test工具异常转换为稳定失败结果(mode, expected_code):
    """超时和不可序列化输出都应转成稳定错误码，不能泄漏堆栈。"""
    async def behavior(arguments):
        if mode == "timeout":
            await asyncio.sleep(0.05)
        return object()

    tool = RecordingTool(behavior)
    result = _run(DAGExecutor(timeout_seconds=0.01).execute(
        _plan(_task("unstable")),
        _registry({"top_menu": tool}),
    ))

    assert result.status == "failed"
    assert result.task_results["unstable"].status == "failed"
    assert result.task_results["unstable"].error_code == expected_code


def test引用字段不存在时任务失败():
    """引用只能读取已完成结果中的存在字段，错误不得静默传给工具。"""
    source = RecordingTool(lambda arguments: _completed_value("source"))
    consumer = RecordingTool(lambda arguments: _completed_value("consumer"))
    result = _run(DAGExecutor().execute(
        _plan(
            _task("source"),
            _task(
                "consumer",
                "rag_search",
                {"query": "${source.missing}"},
                depends_on=("source",),
            ),
        ),
        _registry({"top_menu": source, "rag_search": consumer}),
    ))

    assert result.status == "failed"
    assert result.task_results["consumer"].status == "failed"
    assert result.task_results["consumer"].error_code == "reference_not_found"
    assert consumer.calls == []


def test非法计划不会调用任何工具():
    """Executor 在执行前复用 Validator，非法计划整体失败且无工具副作用。"""
    tool = RecordingTool(lambda arguments: _completed_value("should-not-run"))
    result = _run(DAGExecutor().execute(
        _plan(_task("unknown", "not-registered")),
        _registry({"top_menu": tool}),
    ))

    assert result.status == "failed"
    assert result.task_results["unknown"].status == "failed"
    assert result.task_results["unknown"].error_code == "plan_invalid"
    assert tool.calls == []


async def _completed_value(value: str):
    """为异步假工具返回可序列化的统一结果。"""
    return {"value": value}
