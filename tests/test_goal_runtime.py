"""GR-04 目标运行协调器测试：真实节点边界必须先形成证据，再决定任务停点。"""

from datetime import datetime, timezone

from types import SimpleNamespace

from dag.models import DAGGoal, DAGPlan, DAGTask, DAGTaskResult
from goals.models import GoalContract, GoalScope, GoalStatus, RecoveryAction, SourceRef
from service.goal_runtime import GoalRuntime, build_initial_goal_contracts


NOW = datetime(2026, 10, 16, 2, 0, tzinfo=timezone.utc)
SCOPE = GoalScope("user-runtime", "session-runtime", "epoch-runtime", "task-runtime")


def goal(goal_id: str, node_id: str) -> GoalContract:
    """建立只依赖一个门店查询节点的完整合同，便于精确观察独立分支结果。"""
    return GoalContract(
        scope=SCOPE,
        goal_id=goal_id,
        goal_revision=2,
        plan_revision=2,
        effect_version=0,
        execution_generation=1,
        intent="store_recommendation",
        purpose="query",
        description="找到符合条件的门店 " + goal_id,
        source_ref=SourceRef("source-runtime", SCOPE.epoch, 0, 6),
        object_bindings={},
        constraints={"query_mode": "find_match"},
        supersedes=(),
        incomplete_items=("candidate_found",),
        predicate_id="store_candidates_match",
        expected_effect="read_store_candidates",
        node_ids=(node_id,),
    )


def test_gr_s03_independent_success_survives_other_read_failure():
    """GR-S03：一成一败时保留成功目标，只允许恢复失败查询，整轮不能先发失败终态。"""
    runtime = GoalRuntime((goal("goal-a", "read-a"), goal("goal-b", "read-b")), "run-runtime", "turn-runtime", now=lambda: NOW)
    runtime.capture_success(
        "read-a",
        "search_stores",
        {"keyword": "火锅"},
        {"stores": [{"publicId": "store-a", "name": "合成门店甲"}]},
        action_version=1,
    )
    runtime.capture_failure(
        "read-b",
        "search_stores",
        {"keyword": "烧烤"},
        error_code="DEPENDENCY_UNAVAILABLE",
        retryable=True,
        uncertain=False,
        action_version=1,
    )

    terminal = runtime.evaluate(
        {
            "read-a": DAGTaskResult("read-a", "completed", output={"stores": []}),
            "read-b": DAGTaskResult("read-b", "failed", error_code="DEPENDENCY_UNAVAILABLE"),
        }
    )

    assert [item.status for item in terminal.payload.outcomes] == [GoalStatus.SATISFIED, GoalStatus.RECOVERABLE]
    assert terminal.run_status == "waiting_input"
    assert terminal.can_finish is False
    assert terminal.stop_field == "query"


def test_gr_s06_failed_dependency_does_not_erase_independent_success():
    """GR-S06：依赖失败的后继保持阻塞，另一条无依赖只读结果仍可完成并进入公开结果。"""
    runtime = GoalRuntime((goal("goal-independent", "read-ok"), goal("goal-dependent", "after-failed")), "run-runtime", "turn-runtime", now=lambda: NOW)
    runtime.capture_success(
        "read-ok",
        "search_stores",
        {},
        {"stores": [{"publicId": "store-ok", "name": "合成独立门店"}]},
        action_version=1,
    )

    terminal = runtime.evaluate(
        {
            "read-ok": DAGTaskResult("read-ok", "completed", output={"stores": []}),
            "before-failed": DAGTaskResult("before-failed", "failed", error_code="DEPENDENCY_UNAVAILABLE"),
            "after-failed": DAGTaskResult("after-failed", "blocked", error_code="dependency_failed"),
        }
    )

    by_goal = {item.goal_id: item for item in terminal.payload.outcomes}
    assert by_goal["goal-independent"].status == GoalStatus.SATISFIED
    assert by_goal["goal-dependent"].status == GoalStatus.BLOCKED_DEPENDENCY
    assert terminal.run_status == "waiting_input"


def test_runtime_restores_serialized_evidence_without_replaying_tool():
    """崩溃恢复只读取私有安全证据；序列化内容不得包含完整工具响应或执行键明文。"""
    first = GoalRuntime((goal("goal-a", "read-a"),), "run-runtime", "turn-runtime", now=lambda: NOW)
    first.capture_success(
        "read-a",
        "search_stores",
        {"keyword": "火锅"},
        {"stores": [{"publicId": "store-a", "name": "合成门店", "confirmationGrantId": "禁止持久化"}]},
        action_version=4,
    )

    serialized = first.evidence_refs()
    restored = GoalRuntime((goal("goal-a", "read-a"),), "run-runtime", "turn-runtime", evidence_refs=serialized, now=lambda: NOW)
    terminal = restored.evaluate({"read-a": DAGTaskResult("read-a", "completed", output={})})

    assert terminal.can_finish is True
    assert terminal.run_status == "succeeded"
    assert "confirmationGrantId" not in repr(serialized)
    assert "run-runtime:read-a:4" not in repr(serialized)


def test_runtime_uses_committed_effect_version_for_new_write_evidence():
    """工具事务推进效果版本后，本轮合同和随后公开目标结果必须使用同一新版本。"""
    runtime=GoalRuntime((goal("goal-a","read-a"),),"run-runtime","turn-runtime",now=lambda:NOW)
    runtime.synchronize_effect_version(1)
    runtime.capture_success("read-a","search_stores",{"keyword":"火锅"},{"stores":[{"publicId":"store-a"}]},action_version=1)
    terminal=runtime.evaluate({"read-a":DAGTaskResult("read-a","completed",output={"stores":[]})})
    assert terminal.payload.outcomes[0].effect_version==1
    with __import__("pytest").raises(ValueError,match="不连续"):
        runtime.synchronize_effect_version(3)


def test_unknown_write_is_kept_for_original_receipt_check_and_never_becomes_retryable_input():
    """未知写只登记不明结果和原键核查动作，不能被普通可恢复读取分支改成重试或完成。"""
    write_goal = GoalContract(
        scope=SCOPE,
        goal_id="goal-order",
        goal_revision=2,
        plan_revision=2,
        effect_version=0,
        execution_generation=1,
        intent="group_buy_order",
        purpose="purchase",
        description="创建一份指定套餐订单",
        source_ref=SourceRef("source-runtime", SCOPE.epoch, 0, 6),
        object_bindings={"deal_id": "deal-runtime"},
        constraints={"quantity": 1},
        supersedes=(),
        incomplete_items=("order_receipt",),
        predicate_id="order_created",
        expected_effect="create_order",
        node_ids=("write-order",),
    )
    runtime = GoalRuntime((write_goal,), "run-runtime", "turn-runtime", now=lambda: NOW)
    runtime.capture_failure(
        "write-order",
        "create_group_buy_order",
        {"dealId": "deal-runtime", "quantity": 1},
        error_code="DEPENDENCY_UNAVAILABLE",
        retryable=False,
        uncertain=True,
        action_version=3,
    )

    terminal = runtime.evaluate({"write-order": DAGTaskResult("write-order", "failed", error_code="DEPENDENCY_UNAVAILABLE")})

    assert terminal.payload.outcomes[0].status == GoalStatus.UNKNOWN_OUTCOME
    assert terminal.payload.outcomes[0].allowed_actions == (RecoveryAction.RECHECK_ORIGINAL,)
    assert terminal.can_finish is False
    assert runtime.evidence_refs()[0]["errorClass"] == "unknown_write"


def test_order_write_result_self_contains_stable_object_and_quantity_evidence():
    """建单请求只携带报价和授权时，已校验回执中的套餐与数量仍必须独立证明原目标完成。"""
    contract = GoalContract(
        scope=SCOPE, goal_id="goal-order", goal_revision=2, plan_revision=2, effect_version=0,
        execution_generation=1, intent="group_buy_order", purpose="purchase", description="购买指定套餐",
        source_ref=SourceRef("source-runtime", SCOPE.epoch, 0, 6),
        object_bindings={"deal_id": "deal-runtime"}, constraints={"quantity": 2}, supersedes=(),
        incomplete_items=("order_created",), predicate_id="order_created", expected_effect="order_created",
        node_ids=("write-order",),
    )
    runtime = GoalRuntime((contract,), "run-runtime", "turn-runtime", now=lambda: NOW)
    runtime.synchronize_effect_version(1)
    runtime.capture_success(
        "write-order", "create_group_buy_order",
        {"quoteId": "quote-runtime", "confirmationGrantId": "grant-runtime"},
        {"orderId": "order-runtime", "dealId": "deal-runtime", "quantity": 2, "status": "PENDING_PAYMENT"},
        action_version=1,
    )

    terminal = runtime.evaluate({"write-order": DAGTaskResult("write-order", "completed", output={})})

    assert terminal.payload.outcomes[0].status == GoalStatus.SATISFIED
    assert terminal.payload.outcomes[0].reason_code == "order_created"


def test_initial_composite_plan_replaces_only_matching_server_bootstrap_identity():
    """首次2.3复合规划从可信原文和已校验DAG建立合同；任意客户端目标ID不能借启动路径注入。"""
    fence = {
        "scope": {"userId": "user-runtime", "sessionId": "session-runtime", "conversationEpoch": "epoch-runtime"},
        "conversationTaskId": "task-runtime",
        "executionGeneration": 1,
    }
    request = SimpleNamespace(
        query="查询门店并购买套餐",
        context={
            "taskAdmission": {"fence": fence},
            "conversationSource": {"sourceMessageId": "source-runtime", "conversationEpoch": "epoch-runtime"},
            "goalContext": {"goalRevision": 1, "planRevision": 1, "effectVersion": 0,
                "goalIds": ["bootstrap-task-runtime"]},
        },
    )
    plan = DAGPlan("plan-runtime", "planner", "v1", (
        DAGTask("read-store", "store_info", "get_store_detail", {"storeId": "store-runtime"}, goal_ids=("goal-store",)),
        DAGTask("write-order", "group_buy_order", "create_group_buy_order", {"dealId": "deal-runtime", "quantity": 2,
            "quoteId": "quote-runtime", "confirmationGrantId": "grant-runtime"},
            depends_on=("read-store",), requires_confirmation=True, goal_ids=("goal-order",)),
    ), (
        DAGGoal("goal-store", "查询指定门店", request.query, "planned", "store_info", "query"),
        DAGGoal("goal-order", "购买指定套餐", request.query, "planned", "group_buy_order", "purchase"),
    ))

    contracts = build_initial_goal_contracts(
        {"goalRevision": 1, "planRevision": 1, "effectVersion": 0, "goalContracts": []}, request, plan
    )

    assert [item.goal_id for item in contracts] == ["goal-store", "goal-order"]
    assert contracts[0].predicate_id == "requested_store_fields"
    assert contracts[0].object_bindings == {"store_id": "store-runtime"}
    assert contracts[1].predicate_id == "order_created"
    assert contracts[1].object_bindings == {"deal_id": "deal-runtime"}
    assert contracts[1].constraints == {"quantity": 2}
    assert contracts[1].node_ids == ("write-order",)
    assert all(item.goal_revision == 2 and item.plan_revision == 2 for item in contracts)

    request.context["goalContext"]["goalIds"] = ["client-injected"]
    with __import__("pytest").raises(ValueError, match="启动目标身份"):
        build_initial_goal_contracts(
            {"goalRevision": 1, "planRevision": 1, "effectVersion": 0, "goalContracts": []}, request, plan
        )
