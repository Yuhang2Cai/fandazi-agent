"""把复合意图请求转换为经过校验的 DAG 计划，并写入 LangGraph 状态。

本节点位于意图路由与 DAG Executor 之间。它只负责规划、校验、一次重试和安全序列化；
不会执行任何工具，也不会在两次失败后把用户请求伪装为 ``out_of_scope``。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from typing import Any

from dag.models import DAGGoal, DAGPlan, DAGPlanningRequest, DAGTask
from dag.planner import DAGPlanner, DAGPlannerError
from dag.tool_registry import ToolRegistry, build_project_tool_bindings
from dag.validator import DAGPlanValidator
from intent.models import BUSINESS_TASK_INTENTS
from states.QueryState import QueryState
from utils.logger_handler import logger


_planner: DAGPlanner | None = None
_registry: ToolRegistry | None = None


def serialize_plan(plan: DAGPlan) -> dict[str, Any]:
    """把不可变计划转换为普通字典，确保 LangGraph 检查点可持久化。"""
    return {
        "plan_id": plan.plan_id,
        "planner_model": plan.planner_model,
        "planner_version": plan.planner_version,
        # 显式保存目标及其状态；恢复时不能只凭节点列表猜测目标覆盖。
        "goals": [{"goal_id": goal.goal_id, "description": goal.description,
                   "source": goal.source, "disposition": goal.disposition} for goal in plan.goals],
        "tasks": [
            {
                "task_id": task.task_id,
                "intent": task.intent,
                "tool": task.tool,
                "arguments": dict(task.arguments),
                "depends_on": list(task.depends_on),
                "requires_confirmation": task.requires_confirmation,
                "goal_ids": list(task.goal_ids),
            }
            for task in plan.tasks
        ],
    }


def deserialize_plan(payload: Mapping[str, Any]) -> DAGPlan:
    """从状态中的普通字典恢复计划；字段损坏时抛出 ValueError 阻止执行。"""
    try:
        raw_tasks = payload["tasks"]
        if not isinstance(raw_tasks, list):
            raise ValueError("tasks 必须是列表")
        # 恢复边界也采用当前团购白名单；旧检查点不能绕过新版标签解析进入执行阶段。
        # 只校验任务标签，完整图结构和工具参数仍由独立 Validator 负责。
        for raw_task in raw_tasks:
            if not isinstance(raw_task, Mapping) or raw_task.get("intent") not in BUSINESS_TASK_INTENTS:
                raise ValueError("任务意图不属于当前团购目录")
        tasks = tuple(
            DAGTask(
                task_id=raw_task["task_id"],
                intent=raw_task["intent"],
                tool=raw_task["tool"],
                arguments=dict(raw_task["arguments"]),
                depends_on=tuple(raw_task.get("depends_on", [])),
                requires_confirmation=raw_task.get("requires_confirmation", False),
                goal_ids=tuple(raw_task["goal_ids"]),
            )
            for raw_task in raw_tasks
        )
        return DAGPlan(
            plan_id=payload["plan_id"],
            planner_model=payload["planner_model"],
            planner_version=payload["planner_version"],
            tasks=tasks,
            goals=tuple(DAGGoal(**goal) for goal in payload["goals"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("DAG 计划状态格式或意图非法") from exc


def dag_planner_node(state: QueryState) -> dict[str, Any]:
    """规划并校验复合任务，首次失败时仅按稳定错误码重试一次。"""
    started_at = time.perf_counter()
    trace_id = state.get("intent_trace_id", "")
    intent = state.get("fine_intent")
    query = state.get("query", "")
    if intent != "composite" or not isinstance(query, str) or not query.strip():
        # 上游状态不完整时禁止调用模型，避免无上下文规划产生不可审计副作用。
        logger.warning("DAG 规划状态非法 trace_id=%s", trace_id)
        return {
            "dag_plan_valid": False,
            "dag_planner_attempts": 0,
            "dag_error": "dag_planning_input_invalid",
        }

    registry = _get_registry()
    planner = _get_planner()
    validator = DAGPlanValidator()
    retry_feedback: tuple[str, ...] = ()

    # 一次重试是固定上限，既给模型修复 Schema 的机会，也避免异常计划反复消耗模型资源。
    for attempt in (1, 2):
        request = DAGPlanningRequest(
            query=query,
            trace_id=trace_id,
            allowed_tools=registry.specs(),
        )
        try:
            plan = asyncio.run(planner.plan(request, retry_feedback=retry_feedback))
        except DAGPlannerError as exc:
            logger.warning(
                "DAG 规划失败 trace_id=%s attempt=%s code=%s elapsed_ms=%.2f",
                trace_id,
                attempt,
                exc.code,
                (time.perf_counter() - started_at) * 1000,
            )
            return {
                "dag_plan_valid": False,
                "dag_planner_attempts": attempt,
                "dag_error": f"dag_planner_error:{exc.code}",
            }

        validation = validator.validate(plan, registry)
        validation_codes = tuple(sorted({error.code for error in validation.errors}))
        logger.info(
            "DAG 计划校验 trace_id=%s plan_id=%s task_count=%s valid=%s attempt=%s validation_codes=%s elapsed_ms=%.2f",
            trace_id,
            plan.plan_id,
            len(plan.tasks),
            validation.valid,
            attempt,
            ",".join(validation_codes) or "none",
            (time.perf_counter() - started_at) * 1000,
        )
        if validation.valid:
            # 只有全量校验成功的计划可以写入可执行状态，避免 Executor 接收半合法图。
            return {
                "dag_plan": serialize_plan(plan),
                "dag_plan_id": plan.plan_id,
                "dag_planner_version": plan.planner_version,
                "dag_plan_valid": True,
                "dag_planner_attempts": attempt,
                "dag_validation_errors": (),
            }
        retry_feedback = validation_codes

    # 第二次失败属于受控规划失败，保留错误码供澄清节点和审计定位。
    return {
        "dag_plan_valid": False,
        "dag_planner_attempts": 2,
        "dag_validation_errors": retry_feedback,
        "dag_error": f"dag_plan_validation_failed:{','.join(retry_feedback)}",
    }


def _get_registry() -> ToolRegistry:
    """延迟构造工具注册表，避免简单请求初始化 RAG 和业务工具依赖。"""
    global _registry
    if _registry is None:
        _registry = ToolRegistry(bindings=build_project_tool_bindings())
    return _registry


def _get_planner() -> DAGPlanner:
    """延迟构造重模型 Planner，保持主图导入阶段不访问模型服务。"""
    global _planner
    if _planner is None:
        from langchain_openai import ChatOpenAI
        from utils.envUtils import QWEN_KEY, QWEN_NAME, QWEN_URL

        # Planner 使用独立实例，避免复用单意图回退模型的温度和提示词职责。
        model = ChatOpenAI(
            model=QWEN_NAME,
            temperature=0.1,
            openai_api_key=QWEN_KEY,
            openai_api_base=QWEN_URL,
            streaming=False,
        )
        _planner = DAGPlanner(model)
    return _planner
