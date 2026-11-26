"""执行已校验 DAG 计划，并把执行状态转换为 LangGraph 可消费的数据。

本模块不重新规划、不暴露底层异常，只负责恢复 Planner 节点写入的计划、调用 Executor
和提供等待确认、澄清、失败三个受控响应节点。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from typing import Any

from langchain_core.messages import AIMessage

from dag.executor import DAGExecutor
from dag.models import DAGExecutionResult
from dag.tool_registry import ToolRegistry, build_project_tool_bindings
from node.base_node.dagPlannerNode import deserialize_plan
from states.QueryState import QueryState
from utils.logger_handler import logger


_executor: DAGExecutor | None = None
_registry: ToolRegistry | None = None


def dag_executor_node(state: QueryState) -> dict[str, Any]:
    """读取已校验计划并执行，任何状态损坏或异常都转换为受控失败结果。"""
    trace_id = state.get("intent_trace_id", "")
    started_at = time.perf_counter()
    if state.get("dag_plan_valid") is not True:
        # 防止外部调用方直接伪造 dag_plan 绕过 Planner 节点和 Validator。
        return {
            "dag_error": "dag_plan_not_validated",
            "dag_execution_result": {"status": "failed", "task_results": {}},
        }

    try:
        raw_plan = state.get("dag_plan")
        if not isinstance(raw_plan, Mapping):
            raise ValueError("dag_plan 缺失或不是对象")
        plan = deserialize_plan(raw_plan)
        confirmed_ids = frozenset(state.get("dag_confirmed_task_ids", ()))
        result = asyncio.run(_get_executor().execute(plan, _get_registry(), confirmed_ids))
    except (TypeError, ValueError):
        logger.warning("DAG 执行计划状态非法 trace_id=%s", trace_id)
        return {
            "dag_error": "dag_plan_state_invalid",
            "dag_execution_result": {"status": "failed", "task_results": {}},
        }
    except Exception:
        # Executor 自身的未预期异常不泄漏堆栈、订单或工具输出。
        logger.exception("DAG Executor 异常 trace_id=%s", trace_id)
        return {
            "dag_error": "dag_executor_error",
            "dag_execution_result": {
                "plan_id": state.get("dag_plan_id", ""),
                "status": "failed",
                "task_results": {},
            },
        }

    serialized = _serialize_execution_result(result)
    task_statuses = ",".join(
        sorted({task_result.status for task_result in result.task_results.values()})
    )
    logger.info(
        "DAG 执行完成 trace_id=%s plan_id=%s task_count=%s status=%s task_statuses=%s elapsed_ms=%.2f",
        trace_id,
        result.plan_id,
        len(result.task_results),
        result.status,
        task_statuses,
        (time.perf_counter() - started_at) * 1000,
    )
    return {"dag_execution_result": serialized}


def dag_clarification_node(state: QueryState) -> dict[str, Any]:
    """在 Planner 两次失败后提供简短澄清，不调用普通聊天模型猜测任务。"""
    return {
        "messages": [
            AIMessage(content="这个请求包含多个步骤，但我暂时无法可靠地拆分。请分步骤告诉我先要处理哪一件事。")
        ]
    }


def dag_confirmation_node(state: QueryState) -> dict[str, Any]:
    """提示用户确认高风险任务，确认前不会再次调用 Executor。"""
    return {
        "messages": [
            AIMessage(content="该操作会提交业务申请，需要你的确认后才能继续执行。")
        ]
    }


def dag_failure_node(state: QueryState) -> dict[str, Any]:
    """对执行失败返回受控提示，避免暴露底层工具错误和敏感数据。"""
    return {
        "messages": [
            AIMessage(content="请求中的部分步骤暂时无法完成，请稍后重试或拆分为单个问题。")
        ]
    }


def _serialize_execution_result(result: DAGExecutionResult) -> dict[str, Any]:
    """将数据类执行结果转换为检查点可持久化的普通字典。"""
    return {
        "plan_id": result.plan_id,
        "status": result.status,
        "task_results": {
            task_id: {
                "status": task_result.status,
                "output": task_result.output,
                "error_code": task_result.error_code,
            }
            for task_id, task_result in result.task_results.items()
        },
    }


def _get_registry() -> ToolRegistry:
    """延迟加载与 Planner 相同的工具目录，确保执行白名单一致。"""
    global _registry
    if _registry is None:
        _registry = ToolRegistry(bindings=build_project_tool_bindings())
    return _registry


def _get_executor() -> DAGExecutor:
    """延迟创建无共享任务状态的执行器实例。"""
    global _executor
    if _executor is None:
        _executor = DAGExecutor()
    return _executor
