"""复合计划行为回归：没有旧主意图也能规划，所有目标有去向且子任务禁止递归。"""

import asyncio
import json
from types import SimpleNamespace

from dag.models import DAGPlan, DAGPlanningRequest, DAGTask
from dag.planner import DAGPlanner
from dag.tool_registry import ToolRegistry
from dag.validator import DAGPlanValidator


def test_planner_uses_goals_without_primary_intent():
    """从原文生成两个目标及合法业务节点；强制旧主意图或忽略目标关联会破坏此场景。"""
    payload = {"goals": [
        {"goal_id": "orders", "description": "查本人订单", "source": "查订单", "disposition": "planned"},
        {"goal_id": "help", "description": "解释退款规则", "source": "退款规则", "disposition": "planned"}],
        "tasks": [
            {"task_id": "a", "intent": "group_buy_order", "tool": "list_user_orders", "arguments": {}, "goal_ids": ["orders"]},
            {"task_id": "b", "intent": "faq", "tool": "query_faq", "arguments": {"question": "退款规则"}, "goal_ids": ["help"]}]}
    model = SimpleNamespace(invoke=lambda _: SimpleNamespace(content=json.dumps(payload)))
    request = DAGPlanningRequest(query="查订单并解释退款规则", trace_id="goal-test", allowed_tools=())
    plan = asyncio.run(DAGPlanner(model).plan(request))
    assert {goal.goal_id for goal in plan.goals} == {"orders", "help"}
    assert plan.tasks[0].goal_ids == ("orders",)


def test_validator_rejects_recursive_composite_task():
    """直接构造非法任务也必须被校验器拦截，不能只依赖模型提示词。"""
    plan = DAGPlan("test", "test-model", "test-v1", (DAGTask("a", "composite", "query_faq", {}),))
    result = DAGPlanValidator().validate(plan, ToolRegistry())
    assert "unknown_intent" in {error.code for error in result.errors}


def test_validator_rejects_silently_uncovered_goal():
    """声明 planned 却没有任务覆盖时必须整体拒绝，防止漏目标仍报成功。"""
    goal = SimpleNamespace(goal_id="missing", disposition="planned")
    plan = SimpleNamespace(tasks=(), goals=(goal, SimpleNamespace(goal_id="other", disposition="unsupported")))
    result = DAGPlanValidator().validate(plan, ToolRegistry())
    assert "uncovered_goal" in {error.code for error in result.errors}
