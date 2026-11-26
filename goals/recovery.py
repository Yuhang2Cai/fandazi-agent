"""AG04 有界恢复策略：按工具风险、错误事实和持久预算选择唯一后续动作。

本模块只做确定性裁决与最小回执规范化，不调用业务工具、模型或数据库。外层
``TaskRuntime`` 负责在可信任务围栏内原子消费预算、换读取动作版本并实际调用后端。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum
from typing import Any, Awaitable, Callable, Mapping, Sequence

from conversation.tasks import digest


# 这三类工具会创建报价或确认授权，失败和过期都必须经用户动作重新准备，不能套用只读重试。
WRITE_PREVIEW_TOOLS = frozenset(("create_purchase_quote", "prepare_refund", "prepare_complaint"))
# 四种业务写入一旦发出就只能保留原执行身份；明确拒绝也必须重新准备并取得新确认。
WRITE_TOOLS = frozenset(("create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"))


class RecoveryDisposition(str, Enum):
    """恢复裁决枚举；每个失败只允许落入一个互斥分支。"""

    RETRY_READ = "retry_read"
    STOP_RECOVERABLE = "stop_recoverable"
    STOP_WAITING_INPUT = "stop_waiting_input"
    REPREPARE_AFTER_USER_ACTION = "reprepare_after_user_action"
    REQUIRE_NEW_CONFIRMATION = "require_new_confirmation"
    RECHECK_ORIGINAL = "recheck_original"


@dataclass(frozen=True)
class RecoveryDecision:
    """一次恢复裁决；调用方只能执行这里声明的动作，不得自行换键或扩大工具集。"""

    disposition: RecoveryDisposition
    goal_ids: tuple[str, ...]
    argument_digest: str
    retry_limit: int = 0
    delay_ms: int = 0
    requires_new_action_version: bool = False
    requires_original_execution_key: bool = False


class RecoveryPolicy:
    """依据冻结 r1 上限裁决读取、准备和写入恢复，所有数值在构造时严格校验。"""

    def __init__(self, *, read_retry_limit: int, retry_delay_ms: int, automatic_deadline_ms: int) -> None:
        """保存自动读取重试次数、退避和总期限；布尔值不能冒充整数配置。"""
        values = (read_retry_limit, retry_delay_ms, automatic_deadline_ms)
        if any(type(value) is not int or value <= 0 for value in values):
            raise ValueError("恢复预算必须为正整数")
        if read_retry_limit != 1:
            raise ValueError("r1只允许一次自动读取重试")
        self.read_retry_limit = read_retry_limit
        self.retry_delay_ms = retry_delay_ms
        self.automatic_deadline_ms = automatic_deadline_ms

    def decide(
        self,
        *,
        tool: str,
        goal_ids: Sequence[str],
        argument_digest: str,
        error_code: str,
        retryable: bool,
        uncertain: bool,
        attempts_used: int,
        elapsed_ms: int,
    ) -> RecoveryDecision:
        """按写入不确定→写入拒绝→准备→读取的顺序裁决，防止宽泛 retryable 覆盖安全边界。"""
        goals = tuple(dict.fromkeys(goal_ids))
        if not tool or not goals or len(argument_digest) != 64:
            raise ValueError("恢复裁决缺少工具、目标或参数摘要")
        if type(attempts_used) is not int or attempts_used < 0 or type(elapsed_ms) is not int or elapsed_ms < 0:
            raise ValueError("恢复计数或耗时无效")

        # 网络超时、损坏响应和查无回执均不能证明写入未发生，唯一合法动作是核查原执行身份。
        if tool in WRITE_TOOLS and uncertain:
            return RecoveryDecision(
                RecoveryDisposition.RECHECK_ORIGINAL,
                goals,
                argument_digest,
                requires_original_execution_key=True,
            )
        # 已明确拒绝的写入不会自动重发；业务条件修正后仍须取得新准备和新确认。
        if tool in WRITE_TOOLS:
            return RecoveryDecision(RecoveryDisposition.REQUIRE_NEW_CONFIRMATION, goals, argument_digest)
        # 准备调用会创建新报价或新授权，因此即使底层标记 retryable 也不能在本轮静默重试。
        if tool in WRITE_PREVIEW_TOOLS:
            return RecoveryDecision(RecoveryDisposition.REPREPARE_AFTER_USER_ACTION, goals, argument_digest)

        transient = retryable or error_code in {"DEPENDENCY_UNAVAILABLE", "RATE_LIMITED", "TIMEOUT", "UNAVAILABLE"}
        if not transient:
            return RecoveryDecision(RecoveryDisposition.STOP_WAITING_INPUT, goals, argument_digest)
        # 读取必须同时满足持久次数和本轮总期限；等待本身也计入10秒门槛。
        if attempts_used >= self.read_retry_limit or elapsed_ms + self.retry_delay_ms > self.automatic_deadline_ms:
            return RecoveryDecision(RecoveryDisposition.STOP_RECOVERABLE, goals, argument_digest)
        return RecoveryDecision(
            RecoveryDisposition.RETRY_READ,
            goals,
            argument_digest,
            retry_limit=self.read_retry_limit,
            delay_ms=self.retry_delay_ms,
            requires_new_action_version=True,
        )


class RecoveryDeadline:
    """以单调时钟约束一次自动恢复窗口，避免系统时间回拨延长重试。"""

    def __init__(self, *, total_ms: int, now_ms: Callable[[], int]) -> None:
        """固定开始时刻与总预算；时钟值必须是非负整数毫秒。"""
        if type(total_ms) is not int or total_ms <= 0:
            raise ValueError("恢复总期限必须为正整数")
        started = now_ms()
        if type(started) is not int or started < 0:
            raise ValueError("单调时钟值无效")
        self._now_ms = now_ms
        self._deadline_ms = started + total_ms

    def elapsed_or_expired(self) -> bool:
        """返回当前是否已到期限；异常负时钟视为配置错误而不是延长窗口。"""
        return self.remaining_ms() == 0

    def remaining_ms(self) -> int:
        """返回扣除退避和准备耗时后的剩余毫秒数；过期后固定为零。"""
        current = self._now_ms()
        if type(current) is not int or current < 0:
            raise ValueError("单调时钟值无效")
        # 调用者用这个值约束真实 HTTP，因此准备检查点消耗的时间也计入同一十秒总窗口。
        return max(0, self._deadline_ms - current)

    async def wait(
        self,
        delay_ms: int,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> bool:
        """仅在完整退避仍位于期限内时等待；返回假表示不得再发真实读取。"""
        if type(delay_ms) is not int or delay_ms <= 0:
            raise ValueError("恢复等待必须为正整数")
        current = self._now_ms()
        if type(current) is not int or current < 0:
            raise ValueError("单调时钟值无效")
        if current + delay_ms > self._deadline_ms:
            return False
        await sleep(delay_ms / 1000)
        return not self.elapsed_or_expired()


class ReceiptMismatch(ValueError):
    """原执行回执的摘要、工具或资源字段不符合预期。"""


def normalize_committed_receipt(tool: str, execution_key: str, proof: Mapping[str, Any]) -> dict[str, Any] | None:
    """把 Spring 原键回执规范为判定所需最小结果；unknown 保持空，不伪造完整工具输出。"""
    if proof.get("schemaVersion") != "2.3" or proof.get("executionKeyHash") != digest(execution_key):
        raise ReceiptMismatch("原执行回执摘要不一致")
    state = proof.get("state")
    if state == "unknown":
        resources = proof.get("resources")
        summary = proof.get("summary")
        # unknown 只能解释为何查无事实；资源、业务状态或工具名都会把“不知道”伪装成部分成功。
        if (resources != {} or not isinstance(summary, Mapping) or set(summary) - {"reasonCode"}
                or proof.get("toolName") is not None):
            raise ReceiptMismatch("未知原执行回执夹带业务结果")
        return None
    if state != "committed" or proof.get("toolName") != tool or tool not in WRITE_TOOLS:
        raise ReceiptMismatch("原执行回执工具或状态不一致")
    resources = proof.get("resources")
    summary = proof.get("summary")
    if not isinstance(resources, Mapping) or not isinstance(summary, Mapping):
        raise ReceiptMismatch("原执行回执缺少安全资源摘要")
    mappings = {
        "create_group_buy_order": ("orderId", "orderId"),
        "pay_mock_order": ("orderId", "orderId"),
        "request_refund": ("refundRequestId", "requestId"),
        "submit_complaint": ("complaintTicketId", "ticketId"),
    }
    source, target = mappings[tool]
    identifier = resources.get(source)
    if not isinstance(identifier, str) or not identifier:
        raise ReceiptMismatch("原执行回执缺少对应业务资源")
    result: dict[str, Any] = {target: identifier}
    if isinstance(summary.get("status"), str) and summary["status"]:
        result["status"] = summary["status"]
    return result


def argument_fingerprint(arguments: Mapping[str, Any]) -> str:
    """生成恢复使用的稳定参数摘要；调用方不得用清洗后或新增字段替换原参数。"""
    return digest(arguments)
