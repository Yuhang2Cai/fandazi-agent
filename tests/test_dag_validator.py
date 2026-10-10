"""DAG 计划校验器测试。

本模块验证计划在进入执行器前是否满足结构、工具、参数、依赖和安全约束，
用于防止非法计划被部分执行或把危险内容传递给后端工具。
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from dag.models import DAGGoal, DAGPlan, DAGTask, ToolSpec
from dag.tool_registry import ToolRegistry
from dag.validator import DAGPlanValidator


def _task(
    task_id: str,
    tool: str = "top_menu",
    arguments: dict[str, object] | None = None,
    depends_on: tuple[str, ...] = (),
    requires_confirmation: bool = False,
) -> DAGTask:
    """构造测试任务，集中保持所有测试计划使用同一默认值。"""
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
    """构造测试计划，避免测试重点被无关元数据分散。"""
    # 结构测试使用明确的合成目标关联，保留原调度、异常与确认验收条件。
    return DAGPlan(
        goals=(DAGGoal("synthetic-goal", "合成调度目标", "合成测试输入", "planned"),),
        plan_id="test-plan",
        tasks=tuple(tasks),
        planner_model="test-model",
        planner_version="test-v1",
    )


def _codes(result) -> set[str]:
    """提取稳定错误码，断言不依赖易变的中文错误文案。"""
    return {error.code for error in result.errors}


@pytest.fixture()
def validator() -> DAGPlanValidator:
    """为每个测试提供无共享状态的校验器实例。"""
    return DAGPlanValidator()


@pytest.fixture()
def registry() -> ToolRegistry:
    """使用项目默认工具白名单，覆盖真实计划校验路径。"""
    return ToolRegistry()


def test合法并行计划通过校验(validator, registry):
    """两个互不依赖的只读任务应允许并行执行，防止校验器误拒绝合法 DAG。"""
    result = validator.validate(
        _plan(
            _task("menu", "top_menu"),
            _task(
                "taste",
                "search_menu_by_taste",
                {"tag": "川菜"},
            ),
        ),
        registry,
    )

    assert result.valid is True
    assert result.errors == ()


def test重复任务编号被拒绝(validator, registry):
    """重复编号会破坏依赖映射，必须在执行前整体拒绝。"""
    result = validator.validate(
        _plan(_task("same"), _task("same", "rag_search", {"query": "火锅"})),
        registry,
    )

    assert result.valid is False
    assert "duplicate_task_id" in _codes(result)


def test未知工具被白名单拒绝(validator, registry):
    """计划只能调用注册表中明确允许的工具。"""
    result = validator.validate(_plan(_task("unknown", "run_python")), registry)

    assert result.valid is False
    assert "unknown_tool" in _codes(result)


@pytest.mark.parametrize(
    ("arguments", "expected_code"),
    [
        ({}, "missing_required_argument"),
        ({"tag": 123}, "argument_type_error"),
        ({"tag": "川菜", "extra": "不允许"}, "unexpected_argument"),
    ],
)
def test工具参数必须满足注册表_schema(
    validator, registry, arguments, expected_code
):
    """缺失、类型错误和多余参数都不能进入工具调用。"""
    result = validator.validate(
        _plan(_task("taste", "search_menu_by_taste", arguments)),
        registry,
    )

    assert result.valid is False
    assert expected_code in _codes(result)


def test未知依赖和自依赖被拒绝(validator, registry):
    """依赖必须指向其他已存在任务，避免执行器等待不存在的节点。"""
    result = validator.validate(
        _plan(
            _task("missing", depends_on=("not-exist",)),
            _task("self", depends_on=("self",)),
        ),
        registry,
    )

    assert result.valid is False
    assert {"unknown_dependency", "self_dependency"} <= _codes(result)


def test循环依赖被拒绝(validator, registry):
    """循环依赖没有可执行起点，必须作为完整计划错误返回。"""
    result = validator.validate(
        _plan(
            _task("a", depends_on=("b",)),
            _task("b", depends_on=("a",)),
        ),
        registry,
    )

    assert result.valid is False
    assert "dependency_cycle" in _codes(result)


def test任务数量超过上限被拒绝(validator, registry):
    """限制节点数量，防止模型生成异常大计划拖垮执行资源。"""
    result = validator.validate(
        _plan(*(_task(f"task-{index}") for index in range(9))),
        registry,
    )

    assert result.valid is False
    assert "task_limit_exceeded" in _codes(result)


@pytest.mark.parametrize(
    ("value", "expected_code"),
    [
        ("https://example.com/callback", "dangerous_url"),
        ("SELECT * FROM users", "dangerous_sql"),
        ("bash -c 'echo bad'", "dangerous_shell"),
        ("eval('1 + 1')", "dangerous_code"),
    ],
)
def test危险内容字段被拒绝(validator, registry, value, expected_code):
    """URL、SQL、Shell 和代码片段不得通过参数传递到工具层。"""
    result = validator.validate(
        _plan(_task("unsafe", "rag_search", {"query": value})),
        registry,
    )

    assert result.valid is False
    assert expected_code in _codes(result)


def test高风险工具必须显式确认(validator, registry):
    """退款等高风险工具缺少确认标记时必须阻断，确认后才允许通过。"""
    rejected = validator.validate(
        _plan(
            _task(
                "refund",
                "submit_refund_request",
                {"order_id": "order-001"},
            )
        ),
        registry,
    )
    accepted = validator.validate(
        _plan(
            _task(
                "refund",
                "submit_refund_request",
                {"order_id": "order-001"},
                requires_confirmation=True,
            )
        ),
        registry,
    )

    assert "high_risk_confirmation_required" in _codes(rejected)
    assert accepted.valid is True



@pytest.mark.parametrize(
    ("tool", "risk_level"),
    [("prepare_refund", "write"), ("prepare_complaint", "write"), ("top_menu", "read")],
)
def test非高风险节点不能请求用户确认(validator, registry, tool, risk_level):
    """准备与读取节点只能为实际写入提供数据，误标确认必须在执行前被拒绝。"""
    # 旧默认注册表不含团购准备工具；用同名最小定义覆盖真实的风险级别判断。
    if tool != "top_menu":
        registry.register(ToolSpec(
            name=tool,
            description="合成准备工具",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object"},
            risk_level=risk_level,
        ))
    result = validator.validate(_plan(_task("preview", tool, requires_confirmation=True)), registry)

    # 校验器必须给 Planner 稳定错误码，以便重规划而非执行器抛出 KeyError。
    assert result.valid is False
    assert "unexpected_confirmation" in _codes(result)



def test校验失败时不修改计划也不调用工具(validator, registry, monkeypatch):
    """校验器只产生诊断结果，不能因校验而执行工具或改写原计划。"""
    plan = _plan(_task("unsafe", "rag_search", {"query": "https://example.com"}))
    original = replace(plan, tasks=plan.tasks)

    async def fail_if_invoked(*args, **kwargs):
        raise AssertionError("计划校验阶段不应调用工具")

    monkeypatch.setattr(registry, "invoke", fail_if_invoked)
    result = validator.validate(plan, registry)

    assert result.valid is False
    assert plan == original
