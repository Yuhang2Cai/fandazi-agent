"""AG04目标恢复的公开数据模型。

本模块只表达跨组件公开的目标版本、结果投影与用户恢复动作。执行键、完整工具响应、
确认凭证和私有证据记录不得加入这些模型；私有合同与持久化类型由后续步骤单独定义。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RecoveryAction(StrEnum):
    """客户端可请求的有限恢复动作；枚举值本身不代表获得业务写授权。"""

    RETRY_READS = "retry_reads"
    REPREPARE_REMAINING = "reprepare_remaining"
    REPLAN_REMAINING = "replan_remaining"
    RECHECK_ORIGINAL = "recheck_original"
    DROP_REMAINING = "drop_remaining"


class GoalStatus(StrEnum):
    """用户目标状态；与单个DAG节点的执行状态分开记录。"""

    PENDING = "pending"
    RUNNING = "running"
    SATISFIED = "satisfied"
    WAITING_INPUT = "waiting_input"
    WAITING_CONFIRMATION = "waiting_confirmation"
    RECOVERABLE = "recoverable"
    BLOCKED_DEPENDENCY = "blocked_dependency"
    UNKNOWN_OUTCOME = "unknown_outcome"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AggregateStatus(StrEnum):
    """公开目标集合的聚合状态；优先级由确定性评价器负责，模型不能直接设置。"""

    ALL_SATISFIED = "all_satisfied"
    PARTIAL = "partial"
    WAITING_INPUT = "waiting_input"
    WAITING_CONFIRMATION = "waiting_confirmation"
    RECOVERABLE = "recoverable"
    UNKNOWN_OUTCOME = "unknown_outcome"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PublicModel(BaseModel):
    """公开模型共同边界：使用协议别名并拒绝所有未登记字段。"""

    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)


class GoalContext(PublicModel):
    """一轮2.3请求携带的权威目标版本，供Agent拒绝旧版本或跨目标执行。"""

    goal_revision: int = Field(alias="goalRevision", ge=1)
    plan_revision: int = Field(alias="planRevision", ge=1)
    effect_version: int = Field(alias="effectVersion", ge=0)
    goal_ids: tuple[str, ...] = Field(alias="goalIds", min_length=1, max_length=8)


class PublicGoalResourceSummary(PublicModel):
    """允许发送到客户端的业务资源摘要，不包含授权、内部键或完整工具结果。"""

    resource_type: Literal["store", "deal", "order", "voucher", "coupon", "refund", "complaint"] | None = Field(
        default=None, alias="resourceType"
    )
    resource_id: str | None = Field(default=None, alias="resourceId", min_length=1, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    status: str | None = Field(default=None, min_length=1, max_length=60)
    amount_cents: int | None = Field(default=None, alias="amountCents", ge=0)


class GoalOutcome(PublicModel):
    """单个目标的公开判定结果；satisfied必须由后续纯评价器依据真实证据生成。"""

    goal_id: str = Field(alias="goalId", min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=240)
    status: GoalStatus
    reason_code: str = Field(alias="reasonCode", pattern=r"^[a-z0-9_]+$", min_length=1, max_length=80)
    resource_summary: PublicGoalResourceSummary | None = Field(alias="resourceSummary")
    completed_condition_labels: tuple[str, ...] = Field(alias="completedConditionLabels", max_length=16)
    missing_condition_labels: tuple[str, ...] = Field(alias="missingConditionLabels", max_length=16)
    allowed_actions: tuple[RecoveryAction, ...] = Field(alias="allowedActions", max_length=5)
    goal_revision: int = Field(alias="goalRevision", ge=1)
    plan_revision: int = Field(alias="planRevision", ge=1)
    effect_version: int = Field(alias="effectVersion", ge=0)


class GoalOutcomePayload(PublicModel):
    """目标事件载荷；至少含一个真实目标，避免空集合被误判为全部完成。"""

    aggregate_status: AggregateStatus = Field(alias="aggregateStatus")
    outcomes: tuple[GoalOutcome, ...] = Field(min_length=1, max_length=8)


class GoalProjection(GoalOutcomePayload):
    """Spring持久化并返回客户端的权威公开投影。"""

    schema_version: Literal["2.3"] = Field(alias="schemaVersion")
    conversation_task_id: str = Field(alias="conversationTaskId", min_length=1, max_length=100)
    task_version: int = Field(alias="taskVersion", ge=1)
    goal_revision: int = Field(alias="goalRevision", ge=1)
    plan_revision: int = Field(alias="planRevision", ge=1)
    effect_version: int = Field(alias="effectVersion", ge=0)
    available_actions: tuple[RecoveryAction, ...] = Field(alias="availableActions", max_length=5)


class GoalRecoveryRequest(PublicModel):
    """用户选择恢复时提交的比较并交换前置版本，不携带用户身份或业务授权。"""

    schema_version: Literal["2.3"] = Field(alias="schemaVersion")
    request_id: str = Field(alias="requestId", min_length=1, max_length=100)
    goal_ids: tuple[str, ...] = Field(alias="goalIds", min_length=1, max_length=8)
    action: RecoveryAction
    expected_goal_revision: int = Field(alias="expectedGoalRevision", ge=1)
    expected_plan_revision: int = Field(alias="expectedPlanRevision", ge=1)
    expected_effect_version: int = Field(alias="expectedEffectVersion", ge=0)


class GoalRecoveryResult(PublicModel):
    """恢复请求的权威回执；状态只描述受理结果，不宣称业务目标已经完成。"""

    schema_version: Literal["2.3"] = Field(alias="schemaVersion")
    request_id: str = Field(alias="requestId", min_length=1, max_length=100)
    state: Literal["accepted", "committed", "conflict", "rejected", "needs_attention"]
    action: RecoveryAction
    goal_ids: tuple[str, ...] = Field(alias="goalIds", min_length=1, max_length=8)
    goal_revision: int = Field(alias="goalRevision", ge=1)
    plan_revision: int = Field(alias="planRevision", ge=1)
    effect_version: int = Field(alias="effectVersion", ge=0)
    allowed_actions: tuple[RecoveryAction, ...] = Field(alias="allowedActions", max_length=5)
