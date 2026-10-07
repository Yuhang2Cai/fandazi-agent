"""验证意图分类契约和 DAG 执行契约已经完成职责隔离。"""

from dataclasses import fields

from dag.models import DAGPlan, DAGPlanningRequest, DAGTask, ToolSpec
from intent.models import IntentDecision


def test_intent_decision_does_not_expose_plan_field():
    """意图结果不能携带执行计划，防止分类层直接控制工具调用。"""
    field_names = {field.name for field in fields(IntentDecision)}

    assert "plan" not in field_names


def test_dag_contracts_live_in_dag_module():
    """DAG 相关对象应从独立模块导出，便于后续 Planner 和 Executor 复用。"""
    tool = ToolSpec(
        name="restaurant_search_api",
        description="查询餐厅",
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    )
    request = DAGPlanningRequest(
        query="推荐餐厅并查询评价",
        primary_intent="store_recommendation",
        trace_id="trace-dag-001",
        allowed_tools=(tool,),
    )
    task = DAGTask(
        task_id="search_restaurants",
        intent="store_recommendation",
        tool=tool.name,
        arguments={"category": "川菜"},
    )
    plan = DAGPlan(
        plan_id="plan-001",
        planner_model="heavy-planner-model",
        planner_version="group-buying-dag-planner-v1",
        tasks=(task,),
    )

    assert request.primary_intent == plan.tasks[0].intent
    assert plan.tasks[0].tool == tool.name
