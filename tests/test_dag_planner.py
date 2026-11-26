"""验证 DAG Planner 的提示词约束和严格 JSON 到数据类转换。"""

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID

import pytest

from dag.models import DAGPlanningRequest, ToolSpec
from dag.planner import DAGPlanner, DAGPlannerError


class FakePlannerModel:
    """提供可控模型响应，验证 Planner 不依赖真实大模型服务。"""

    def __init__(self, payload=None, content: str | None = None, error=None):
        self.payload = payload
        self.content = content
        self.error = error
        self.prompts: list[str] = []

    async def ainvoke(self, prompt: str):
        """记录完整提示词并返回模型文本或预设异常。"""
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        if self.content is not None:
            return SimpleNamespace(content=self.content)
        return SimpleNamespace(content=json.dumps(self.payload, ensure_ascii=False))


def planning_request() -> DAGPlanningRequest:
    """构造团购复合请求和合成工具目录；这里仅测规划协议，不调用真实 Spring。"""
    return DAGPlanningRequest(
        query="推荐附近的团购火锅门店，然后查询第一家门店的评价",
        trace_id="trace-planner-001",
        allowed_tools=(
            ToolSpec(
                name="search_stores",
                description="查询附近团购门店",
                input_schema={"type": "object", "properties": {"keyword": {"type": "string"}}},
                output_schema={"type": "array"},
            ),
            ToolSpec(
                name="search_reviews",
                description="查询团购门店评价",
                input_schema={"type": "object", "properties": {"storeId": {"type": "string"}}},
                output_schema={"type": "object"},
            ),
        ),
    )


def valid_payload() -> dict:
    """构造 Planner 应接受的最小任务图响应。"""
    return {
        "goals": [
            {"goal_id":"g1","description":"推荐门店","source":"推荐门店","disposition":"planned"},
            {"goal_id":"g2","description":"查评价","source":"查询门店评价","disposition":"planned"}],
        "tasks": [
            {
                "task_id": "search_stores",
                "goal_ids": ["g1"],
                "intent": "store_recommendation",
                "tool": "search_stores",
                "arguments": {"keyword": "火锅"},
            },
            {
                "task_id": "query_reviews",
                "goal_ids": ["g2"],
                "intent": "review_query",
                "tool": "search_reviews",
                # 使用当前引用协议，不让旧外卖式下标语法出现在有效计划样例中。
                "arguments": {"storeId": "${search_stores.stores.0.storeId}"},
                "depends_on": ["search_stores"],
                "requires_confirmation": False,
            },
        ]
    }


def test_planner_parses_valid_plan_and_generates_server_plan_id():
    """合法模型响应应转换为 DAGPlan，并由服务端生成计划 ID。"""
    model = FakePlannerModel(payload=valid_payload())
    planner = DAGPlanner(model)

    plan = asyncio.run(planner.plan(planning_request()))

    UUID(plan.plan_id)
    assert plan.planner_model == "heavy-planner-model"
    assert plan.planner_version == "group-buying-dag-goals-v2"
    assert len(plan.tasks) == 2
    assert plan.tasks[1].depends_on == ("search_stores",)
    assert "大众点评类美食 APP" in model.prompts[0]
    assert "禁止生成 URL、SQL、Shell" in model.prompts[0]
    assert "任意可执行代码" in model.prompts[0]
    assert "search_stores" in model.prompts[0]


def test_planner_rejects_invalid_json():
    """模型返回非 JSON 文本时必须失败，不能猜测或修补计划。"""
    planner = DAGPlanner(FakePlannerModel(content="这不是 JSON"))

    with pytest.raises(DAGPlannerError, match="不是合法 JSON"):
        asyncio.run(planner.plan(planning_request()))


@pytest.mark.parametrize(
    "payload",
    [
        {"tasks": [], "plan_id": "model-controlled"},
        {**valid_payload(), "tasks": [{**valid_payload()["tasks"][0], "unexpected": True}]},
        {**valid_payload(), "tasks": [{**valid_payload()["tasks"][0], "primary_intent": "group_buy_order"}]},
    ],
)
def test_planner_rejects_extra_top_level_or_task_fields(payload):
    """模型不能注入计划 ID、主意图或未声明字段，防止越权控制执行流程。"""
    planner = DAGPlanner(FakePlannerModel(payload=payload))

    with pytest.raises(DAGPlannerError, match="未声明字段"):
        asyncio.run(planner.plan(planning_request()))


def test_planner_rejects_more_than_eight_tasks():
    """计划节点超过上限时必须拒绝，避免模型制造不可控的执行图。"""
    payload = {**valid_payload(), "tasks": [
        {
            "task_id": f"task_{index}",
            "goal_ids": ["g1"],
            "intent": "store_recommendation",
            "tool": "search_stores",
            "arguments": {},
        }
        for index in range(9)
    ]}
    planner = DAGPlanner(FakePlannerModel(payload=payload))

    with pytest.raises(DAGPlannerError, match="不能超过 8 个"):
        asyncio.run(planner.plan(planning_request()))


def test_planned_goals_without_tasks_are_rejected_before_execution():
    """空节点允许表示待澄清目标，但宣称已规划的目标无任务覆盖必须被校验器拒绝。"""
    from dag.validator import DAGPlanValidator
    from dag.tool_registry import ToolRegistry
    payload = {**valid_payload(), "tasks": []}
    plan = asyncio.run(DAGPlanner(FakePlannerModel(payload=payload)).plan(planning_request()))
    registry = ToolRegistry(specs=planning_request().allowed_tools)
    result = DAGPlanValidator().validate(plan,registry)
    assert not result.valid and "uncovered_goal" in {item.code for item in result.errors}


def test_planner_converts_model_exception_to_stable_error():
    """重模型异常应转换为稳定错误码，交给上层决定重试或兜底。"""
    planner = DAGPlanner(FakePlannerModel(error=TimeoutError("planner timeout")))

    with pytest.raises(DAGPlannerError) as error:
        asyncio.run(planner.plan(planning_request()))

    assert error.value.code == "planner_model_error"
