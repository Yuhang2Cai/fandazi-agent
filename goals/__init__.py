"""AG04目标完成检查与受控恢复模块。

本包保存目标协议、纯判定、恢复策略和协调器；GR-01只建立严格配置与版本边界，
后续任务再逐步接入持久化和业务执行。
"""

from goals.models import (
    AggregateStatus,
    GoalContext,
    GoalOutcome,
    GoalOutcomePayload,
    GoalProjection,
    GoalRecoveryRequest,
    GoalRecoveryResult,
    GoalStatus,
    RecoveryAction,
)

# 明确公开边界，防止后续调用方从模块内部导入私有执行字段并写入事件。
__all__ = [
    "AggregateStatus", "GoalContext", "GoalOutcome", "GoalOutcomePayload", "GoalProjection",
    "GoalRecoveryRequest", "GoalRecoveryResult", "GoalStatus", "RecoveryAction",
]
