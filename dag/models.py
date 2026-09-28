"""定义 DAG 规划和执行阶段共享的数据契约。

意图识别层只返回是否为复合请求以及主意图；进入 DAG 流程后，Planner、Validator
和 Executor 通过本模块的数据类传递计划，防止模型分类结果和执行计划相互污染。
"""

from dataclasses import dataclass
from typing import Any, Literal, Mapping

from intent.models import IntentName


@dataclass(frozen=True)
class ToolSpec:
    """描述一个允许 DAG Planner 选择的后端工具及其参数边界。"""

    name: str
    description: str
    input_schema: Mapping[str, Any]
    output_schema: Mapping[str, Any]
    risk_level: Literal["read", "write", "high_risk"] = "read"


@dataclass(frozen=True)
class DAGPlanningRequest:
    """向独立重模型 Planner 提供的规划输入。"""

    query: str
    primary_intent: IntentName
    trace_id: str
    allowed_tools: tuple[ToolSpec, ...]


@dataclass(frozen=True)
class DAGTask:
    """描述 DAG 中一个尚未执行的后端任务节点。"""

    task_id: str
    intent: IntentName
    tool: str
    arguments: Mapping[str, Any]
    depends_on: tuple[str, ...] = ()
    requires_confirmation: bool = False


@dataclass(frozen=True)
class DAGPlan:
    """描述 Planner 生成、Validator 校验后交给 Executor 的任务图。"""

    plan_id: str
    planner_model: str
    planner_version: str
    tasks: tuple[DAGTask, ...]


@dataclass(frozen=True)
class DAGTaskResult:
    """保存单个 DAG 任务的执行状态和可序列化结果。"""

    task_id: str
    status: Literal[
        "pending",
        "running",
        "completed",
        "failed",
        "blocked",
        "waiting_confirmation",
    ]
    output: Any = None
    error_code: str | None = None


@dataclass(frozen=True)
class DAGExecutionResult:
    """保存整个 DAG 的执行结果，供响应节点生成最终答复。"""

    plan_id: str
    status: Literal["completed", "failed", "waiting_confirmation"]
    task_results: Mapping[str, DAGTaskResult]
