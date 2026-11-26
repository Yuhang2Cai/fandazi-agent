"""GR-05 有界恢复策略测试：读取、准备和写入必须走互斥的恢复路径。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from conversation.task_control import TaskRuntime
from conversation.tasks import digest
from dag.models import ToolSpec
from dag.tool_registry import ToolRegistry
from goals.models import GoalContract, GoalScope, SourceRef
from goals.recovery import RecoveryDecision, RecoveryDisposition, RecoveryPolicy
from service.dag_runtime import SpringDagRegistry
from service.goal_runtime import GoalRuntime
from service.models import ToolFailure


NOW = datetime(2026, 10, 16, 9, 0, tzinfo=timezone.utc)
SCOPE = GoalScope("user-recovery", "session-recovery", "epoch-recovery", "task-recovery")


def _goal(goal_id: str, node_id: str) -> GoalContract:
    """建立只归属单个读取节点的合同，确保预算和参数摘要不会串到另一目标。"""
    return GoalContract(
        scope=SCOPE,
        goal_id=goal_id,
        goal_revision=2,
        plan_revision=3,
        effect_version=0,
        execution_generation=1,
        intent="store_recommendation",
        purpose="query",
        description="查询符合条件的门店",
        source_ref=SourceRef("source-recovery", SCOPE.epoch, 0, 8),
        object_bindings={},
        constraints={"query_mode": "find_match"},
        supersedes=(),
        incomplete_items=("candidate_found",),
        predicate_id="store_candidates_match",
        expected_effect="read_store_candidates",
        node_ids=(node_id,),
    )


def test_gr_s04_transient_read_allows_one_same_input_real_retry() -> None:
    """GR-S04：暂时读取故障只允许同目标、同参数的一次真实重试。"""
    runtime = GoalRuntime((_goal("goal-read", "read-store"),), "run-recovery", "turn-recovery", now=lambda: NOW)

    decision = runtime.recover(
        "read-store",
        "search_stores",
        {"keyword": "火锅", "cityCode": "310000"},
        error_code="DEPENDENCY_UNAVAILABLE",
        retryable=True,
        uncertain=False,
        elapsed_ms=200,
    )

    assert decision.disposition == RecoveryDisposition.RETRY_READ
    assert decision.goal_ids == ("goal-read",)
    assert decision.retry_limit == 1
    assert decision.argument_digest
    assert decision.requires_new_action_version is True


def test_gr_s05_budget_or_deadline_exhaustion_stops_without_looping() -> None:
    """GR-S05：预算已消费或总期限已到时必须停在可恢复状态，不能继续循环调用。"""
    policy = RecoveryPolicy(read_retry_limit=1, retry_delay_ms=200, automatic_deadline_ms=10_000)

    exhausted = policy.decide(
        tool="search_stores",
        goal_ids=("goal-read",),
        argument_digest="a" * 64,
        error_code="DEPENDENCY_UNAVAILABLE",
        retryable=True,
        uncertain=False,
        attempts_used=1,
        elapsed_ms=500,
    )
    expired = policy.decide(
        tool="search_stores",
        goal_ids=("goal-read",),
        argument_digest="a" * 64,
        error_code="DEPENDENCY_UNAVAILABLE",
        retryable=True,
        uncertain=False,
        attempts_used=0,
        elapsed_ms=9_900,
    )

    assert exhausted.disposition == RecoveryDisposition.STOP_RECOVERABLE
    assert expired.disposition == RecoveryDisposition.STOP_RECOVERABLE


def test_gr_s08_preview_and_write_are_never_automatic_read_retries() -> None:
    """GR-S08/14：准备失败等待新准备，明确写拒绝等待纠正，未知写只核原执行键。"""
    policy = RecoveryPolicy(read_retry_limit=1, retry_delay_ms=200, automatic_deadline_ms=10_000)
    common = dict(goal_ids=("goal-write",), argument_digest="b" * 64, attempts_used=0, elapsed_ms=0)

    preview = policy.decide(
        tool="create_purchase_quote", error_code="EXPIRED", retryable=True, uncertain=False, **common
    )
    rejected = policy.decide(
        tool="create_group_buy_order", error_code="CONFLICT", retryable=False, uncertain=False, **common
    )
    unknown = policy.decide(
        tool="create_group_buy_order", error_code="DEPENDENCY_UNAVAILABLE", retryable=False, uncertain=True, **common
    )

    assert preview.disposition == RecoveryDisposition.REPREPARE_AFTER_USER_ACTION
    assert rejected.disposition == RecoveryDisposition.REQUIRE_NEW_CONFIRMATION
    assert unknown.disposition == RecoveryDisposition.RECHECK_ORIGINAL
    assert unknown.requires_original_execution_key is True


def test_gr_s04_task_runtime_consumes_persistent_budget_before_rotating_read_action() -> None:
    """真实第二次读取必须先消费持久预算，再为同参数分配更大的动作版本并保存检查点。"""
    fence = {
        "scope": {"userId": "user-recovery", "sessionId": "session-recovery", "conversationEpoch": "epoch-recovery"},
        "conversationTaskId": "task-recovery",
        "runId": "run-recovery",
        "turnId": "turn-recovery",
        "focusVersion": 0,
        "taskVersion": 1,
        "executionGeneration": 1,
    }
    admission = {
        "fence": fence,
        "sourceMessageId": "source-recovery",
        "protocolVersion": "2.3",
        "admissionState": "admitted",
        "mayExecuteTools": True,
        "commandId": None,
    }

    class Store:
        """只记录预算消费和检查点保存，模拟同一持久事务边界。"""

        def __init__(self) -> None:
            self.consumed: tuple[tuple[str, ...], int] | None = None
            self.saved = 0

        def consume_recovery_budget(self, actual_fence, owner, keys, limit):
            """验证调用方携带原围栏并一次消费全部目标键。"""
            assert actual_fence == fence and owner == "owner-recovery"
            self.consumed = (tuple(keys), limit)
            return {key: 1 for key in keys}

        def guard(self, actual_fence, owner):
            """本测试的围栏始终保持当前。"""
            assert actual_fence == fence and owner == "owner-recovery"

        def save_checkpoint(self, actual_fence, owner, state):
            """保存新动作版本并返回单调检查点版本。"""
            assert actual_fence == fence and owner == "owner-recovery"
            self.saved += 1
            return self.saved

    class Authority:
        """返回与入口完全相同的权威许可，排除控制竞争对本例的干扰。"""

        async def admission(self, request):
            return {"admission": admission}

    store = Store()
    runtime = TaskRuntime(store, Authority(), enabled=True)
    request = SimpleNamespace(context={"taskAdmission": admission})
    state = {
        "actionVersion": 1,
        "taskActions": {
            "read-store": {
                "tool": "search_stores",
                "fingerprint": digest(["search_stores", {"keyword": "火锅"}]),
                "generation": 1,
                "version": 1,
                "outcome": "rejected",
            }
        },
    }
    decision = RecoveryDecision(
        RecoveryDisposition.RETRY_READ,
        ("goal-read",),
        digest({"keyword": "火锅"}),
        retry_limit=1,
        delay_ms=200,
        requires_new_action_version=True,
    )

    async def exercise() -> int:
        """绑定本轮可信认领后执行一次读取恢复准备。"""
        token = runtime.current.set(
            {
                "request": request,
                "fence": fence,
                "owner": "owner-recovery",
                "save_lock": asyncio.Lock(),
                "action_lock": asyncio.Lock(),
            }
        )
        try:
            return await runtime.prepare_read_retry(state, "read-store", "search_stores", {"keyword": "火锅"}, decision)
        finally:
            runtime.current.reset(token)

    version = asyncio.run(exercise())

    expected_key = "automatic-read:goal-read:read-store:" + decision.argument_digest
    assert store.consumed == ((expected_key,), 1)
    assert version == 2 and state["taskActions"]["read-store"]["version"] == 2
    assert state["taskActions"]["read-store"]["outcome"] == "reserved"
    assert store.saved == 1


def test_gr_s05_persisted_deadline_survives_reentry_and_wall_clock_rollback(monkeypatch) -> None:
    """同一节点重新进入时沿用已保存期限；系统时间回拨也不能把十秒窗口扩大。"""
    fence = {
        "scope": {"userId": "user-recovery", "sessionId": "session-recovery", "conversationEpoch": "epoch-recovery"},
        "conversationTaskId": "task-recovery", "runId": "run-recovery", "turnId": "turn-recovery",
        "focusVersion": 0, "taskVersion": 1, "executionGeneration": 1,
    }
    admission = {
        "fence": fence, "sourceMessageId": "source-recovery", "protocolVersion": "2.3",
        "admissionState": "admitted", "mayExecuteTools": True, "commandId": None,
    }

    class Store:
        """提供期限测试所需的最小持久接口，并记录首次窗口保存次数。"""

        def __init__(self) -> None:
            self.saved = 0

        def recovery_rounds(self, actual_fence, key):
            """本场景尚未消费重试次数，只核对调用沿原围栏读取。"""
            assert actual_fence == fence and key.startswith("automatic-read:goal-read:read-store:")
            return 0

        def guard(self, actual_fence, owner):
            """保持同一权威认领，排除控制竞争。"""
            assert actual_fence == fence and owner == "owner-recovery"

        def save_checkpoint(self, actual_fence, owner, state):
            """期限首次创建时持久化，后续读取不得改写起点。"""
            self.guard(actual_fence, owner)
            self.saved += 1
            return self.saved

    class Authority:
        """返回与入口相同的许可，使测试聚焦持久期限。"""

        async def admission(self, request):
            return {"admission": admission}

    clock_ns = [100_000_000_000]
    monkeypatch.setattr("conversation.task_control.time.time_ns", lambda: clock_ns[0])
    store = Store()
    runtime = TaskRuntime(store, Authority(), enabled=True)
    request = SimpleNamespace(context={"taskAdmission": admission})
    state: dict = {}
    decision = RecoveryDecision(
        RecoveryDisposition.RETRY_READ, ("goal-read",), "a" * 64,
        retry_limit=1, delay_ms=200, requires_new_action_version=True,
    )

    async def exercise() -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]:
        """在同一持久状态上模拟首次进入、前进一秒和墙钟回拨。"""
        token = runtime.current.set({
            "request": request, "fence": fence, "owner": "owner-recovery",
            "save_lock": asyncio.Lock(), "action_lock": asyncio.Lock(),
        })
        try:
            first = await runtime.read_retry_status(state, "read-store", decision)
            clock_ns[0] += 1_000_000_000
            second = await runtime.read_retry_status(state, "read-store", decision)
            clock_ns[0] -= 2_000_000_000
            rollback = await runtime.read_retry_status(state, "read-store", decision)
            return first, second, rollback
        finally:
            runtime.current.reset(token)

    first, second, rollback = asyncio.run(exercise())
    assert first == (0, 0, 10_000)
    assert second == (0, 1_000, 9_000)
    assert rollback == (0, 0, 10_000)
    assert store.saved == 1
    assert len(state["goalRecoveryWindows"]) == 1


def test_gr_s04_registry_retries_real_backend_once_with_new_action_version() -> None:
    """DAG边界的第二次调用必须真的到达后端，并使用恢复协调器已保存的新版本。"""
    state = {
        "actionVersion": 1,
        "taskActions": {
            "read-store": {
                "tool": "search_stores",
                "fingerprint": digest(["search_stores", {"keyword": "火锅"}]),
                "generation": 1,
                "version": 1,
                "outcome": "reserved",
            }
        },
    }

    class Runtime:
        """模拟已通过单元测试的持久协调边界，只允许一次版本推进。"""

        def active(self):
            return {"owner": "owner-recovery"}

        async def read_retry_status(self, actual_state, node, decision):
            assert actual_state is state and node == "read-store"
            return 0, 0, 10_000

        async def prepare_read_retry(self, actual_state, node, tool, arguments, decision):
            assert decision.requires_new_action_version is True
            actual_state["actionVersion"] = 2
            actual_state["taskActions"][node].update(version=2, outcome="reserved")
            return 2

    class Engine:
        """首次返回暂时故障，第二次只在新版本可见时返回真实查询结果。"""

        def __init__(self) -> None:
            self.task_runtime = Runtime()
            self.calls: list[int] = []

        async def _call(self, actual_state, request, emit, name, arguments, label, task_id):
            version = actual_state["taskActions"][task_id]["version"]
            self.calls.append(version)
            if len(self.calls) == 1:
                actual_state["taskActions"][task_id]["outcome"] = "rejected"
                raise ToolFailure("DEPENDENCY_UNAVAILABLE", "合成暂时故障", retryable=True)
            return {"stores": [{"publicId": "store-gr05", "name": "合成门店"}]}

        async def save(self, actual_state):
            assert actual_state is state

    events: list[tuple[str, dict]] = []

    async def emit(kind, payload, *unused, **ignored):
        events.append((kind, payload))

    engine = Engine()
    registry = SpringDagRegistry.__new__(SpringDagRegistry)
    ToolRegistry.__init__(
        registry,
        specs=(
            ToolSpec(
                name="search_stores",
                description="合成读取",
                input_schema={"type": "object", "properties": {"keyword": {"type": "string"}}, "required": ["keyword"], "additionalProperties": False},
                output_schema={"type": "object"},
                risk_level="read",
            ),
        ),
    )
    registry.engine, registry.state, registry.request, registry.emit = engine, state, SimpleNamespace(), emit
    registry.goal_runtime = GoalRuntime((_goal("goal-read", "read-store"),), "run-recovery", "turn-recovery", now=lambda: NOW)

    result = asyncio.run(registry.invoke_task("read-store", "search_stores", {"keyword": "火锅"}))

    assert result["stores"][0]["publicId"] == "store-gr05"
    assert engine.calls == [1, 2]
    assert registry.goal_runtime.evidence_refs()[0]["resultRevision"] == 2
    assert state["completedTasks"]["read-store"] == result
