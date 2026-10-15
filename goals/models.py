"""AG04目标恢复的公开数据模型与 Agent 私有判定合同。

公开模型表达跨组件目标版本、结果投影与用户恢复动作；私有 ``GoalContract`` 和
``EvidenceRecord`` 只在 Agent 内使用。确认凭证和完整工具响应不得加入公开投影。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Any, Literal, Mapping

try:
    # 生产镜像使用 Python 3.12，可直接采用标准 ``StrEnum``；本地既有验收环境仍是 Python 3.10。
    from enum import StrEnum
except ImportError:
    from enum import Enum

    class StrEnum(str, Enum):
        """为 Python 3.10 提供与标准字符串枚举相同的值和字符串表现，避免本地验收无法导入协议模型。"""

        def __str__(self) -> str:
            """返回协议值而非枚举成员名，使日志、Pydantic 和新版 Python 的行为一致。"""
            return self.value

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


class EvidenceError(StrEnum):
    """证据采集结果分类；未知写与普通读取失败必须走不同恢复分支。"""

    NONE = "none"
    TRANSIENT_READ = "transient_read"
    PERMANENT_READ = "permanent_read"
    UNKNOWN_WRITE = "unknown_write"
    REJECTED_WRITE = "rejected_write"


@dataclass(frozen=True)
class GoalScope:
    """私有目标归属范围；四个字段共同参与证据隔离，不能只按 goalId 匹配。"""

    user_id: str
    session_id: str
    epoch: str
    task_id: str

    def __post_init__(self) -> None:
        """拒绝空作用域，避免空字符串把不同账号或任务折叠为同一目标。"""
        if any(not isinstance(value, str) or not value or len(value) > 100 for value in self.__dict__.values()):
            raise ValueError("目标作用域无效")


@dataclass(frozen=True)
class SourceRef:
    """目标在可信用户原文中的来源区间；epoch 必须与目标作用域一致。"""

    source_message_id: str
    conversation_epoch: str
    start: int
    end: int

    def __post_init__(self) -> None:
        """核对来源身份和半开区间，防止模型伪造负数或倒置文本范围。"""
        if (
            not isinstance(self.source_message_id, str)
            or not self.source_message_id
            or not isinstance(self.conversation_epoch, str)
            or not self.conversation_epoch
            or type(self.start) is not int
            or type(self.end) is not int
            or self.start < 0
            or self.end <= self.start
        ):
            raise ValueError("目标来源无效")


@dataclass(frozen=True)
class GoalContract:
    """Agent 私有目标合同；只保存受控判据键和安全约束，不保存可执行表达式。"""

    scope: GoalScope
    goal_id: str
    goal_revision: int
    plan_revision: int
    effect_version: int
    execution_generation: int
    intent: str
    purpose: str
    description: str
    source_ref: SourceRef
    object_bindings: Mapping[str, Any]
    constraints: Mapping[str, Any]
    supersedes: tuple[str, ...]
    incomplete_items: tuple[str, ...]
    predicate_id: str
    expected_effect: str
    node_ids: tuple[str, ...]
    cancelled: bool = False

    def __post_init__(self) -> None:
        """验证合同结构；判据只允许目录式标识，后续策略再核 intent/purpose 组合。"""
        if not isinstance(self.scope, GoalScope) or not isinstance(self.source_ref, SourceRef):
            raise ValueError("目标作用域或来源类型无效")
        if self.source_ref.conversation_epoch != self.scope.epoch:
            raise ValueError("目标来源不属于当前 epoch")
        if not isinstance(self.goal_id, str) or not self.goal_id or len(self.goal_id) > 100:
            raise ValueError("目标身份无效")
        versions = (self.goal_revision, self.plan_revision, self.execution_generation)
        if any(type(value) is not int or value < 1 for value in versions) or type(self.effect_version) is not int or self.effect_version < 0:
            raise ValueError("目标版本无效")
        if not isinstance(self.intent, str) or not self.intent or not isinstance(self.purpose, str) or not self.purpose:
            raise ValueError("目标意图或目的无效")
        if not isinstance(self.description, str) or not self.description or len(self.description) > 240:
            raise ValueError("目标描述无效")
        if not isinstance(self.object_bindings, Mapping) or not isinstance(self.constraints, Mapping):
            raise ValueError("目标对象或限制无效")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,79}", self.predicate_id or ""):
            raise ValueError("目标判据标识无效")
        if not isinstance(self.expected_effect, str) or not self.expected_effect:
            raise ValueError("目标预期效果无效")
        if not self.node_ids or len(self.node_ids) > 8 or len(set(self.node_ids)) != len(self.node_ids):
            raise ValueError("目标节点归属无效")
        references = self.node_ids + self.incomplete_items + self.supersedes
        if any(not isinstance(value, str) or not value for value in references):
            raise ValueError("目标引用无效")
        if type(self.cancelled) is not bool:
            raise ValueError("目标取消状态无效")


@dataclass(frozen=True)
class EvidenceRecord:
    """一次真实工具或业务回执的私有安全证据；完整响应继续由大结果证据仓保存。"""

    scope: GoalScope
    goal_id: str
    node_id: str
    tool_name: str
    run_id: str
    turn_id: str
    execution_key_hash: str
    argument_digest: str
    result_ref: str
    goal_revision: int
    execution_generation: int
    source_revision: int
    result_revision: int
    captured_at: datetime
    facts: Mapping[str, Any]
    error_class: EvidenceError = EvidenceError.NONE
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        """拒绝缺归属、弱摘要和无时区时间；内容字段仍由固定 predicate 逐项读取。"""
        identifiers = (self.goal_id, self.node_id, self.tool_name, self.run_id, self.turn_id, self.result_ref)
        if not isinstance(self.scope, GoalScope) or any(not isinstance(value, str) or not value for value in identifiers):
            raise ValueError("目标证据归属无效")
        if not re.fullmatch(r"[0-9a-f]{64}", self.execution_key_hash or "") or not re.fullmatch(r"[0-9a-f]{64}", self.argument_digest or ""):
            raise ValueError("目标证据摘要无效")
        versions = (self.goal_revision, self.execution_generation, self.source_revision, self.result_revision)
        if any(type(value) is not int or value < 1 for value in versions):
            raise ValueError("目标证据版本无效")
        if not isinstance(self.captured_at, datetime) or self.captured_at.tzinfo is None:
            raise ValueError("目标证据时间无效")
        if self.expires_at is not None and (not isinstance(self.expires_at, datetime) or self.expires_at.tzinfo is None):
            raise ValueError("目标证据过期时间无效")
        if not isinstance(self.facts, Mapping) or not isinstance(self.error_class, EvidenceError):
            raise ValueError("目标证据内容无效")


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

    def public_dump(self) -> dict[str, Any]:
        """生成与冻结2.3 Schema一致的公开字典，同时保留结果摘要的三态语义。

        ``resourceSummary=null`` 表示该目标没有可公开资源，因此必须保留；摘要对象内部
        没有取到的可选字段则必须省略，不能把 ``null`` 发送给只接受字符串或整数的协议字段。
        返回值是新字典，清理过程不会修改冻结的 Pydantic 结果对象。
        """
        payload = self.model_dump(by_alias=True, mode="json")
        for outcome in payload["outcomes"]:
            summary = outcome.get("resourceSummary")
            if isinstance(summary, dict):
                # 摘要字段来自固定白名单；这里只删除空值，不扩展任何私有工具结果。
                outcome["resourceSummary"] = {key: value for key, value in summary.items() if value is not None}
        return payload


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
