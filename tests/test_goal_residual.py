"""GR-06 剩余计划红测：冻结已提交屏障、目标集合、来源与共享依赖闭包。"""

from dataclasses import replace
from datetime import datetime, timezone

import pytest

from dag.models import DAGGoal, DAGPlan, DAGTask, ToolSpec
from dag.tool_registry import ToolRegistry
from goals.models import EvidenceRecord, GoalContract, GoalScope, SourceRef


NOW = datetime(2026, 10, 16, 3, 30, tzinfo=timezone.utc)
SCOPE = GoalScope("user-residual", "session-residual", "epoch-residual", "task-residual")


def registry() -> ToolRegistry:
    """建立只含本组所需工具的严格目录，避免历史外卖工具掩盖越权错误。"""
    object_schema = {
        "type": "object",
        "properties": {
            "maxPriceCents": {"type": "integer"},
            "facility": {"type": "string"},
            "query": {"type": "string"},
            "quoteId": {"type": "string"},
            "confirmationGrantId": {"type": "string"},
        },
        "additionalProperties": False,
    }
    return ToolRegistry(
        specs=(
            ToolSpec("search_stores", "查询门店", object_schema, {"type": "object"}, "read"),
            ToolSpec("get_store_detail", "读取门店", object_schema, {"type": "object"}, "read"),
            ToolSpec("query_faq", "查询帮助", object_schema, {"type": "object"}, "read"),
            ToolSpec("create_group_buy_order", "创建订单", object_schema, {"type": "object"}, "high_risk"),
            ToolSpec("submit_complaint", "提交投诉", object_schema, {"type": "object"}, "high_risk"),
        )
    )


def contract(goal_id: str, node_ids: tuple[str, ...], *, intent: str = "store_recommendation", purpose: str = "query") -> GoalContract:
    """构造带可信原文来源的活动合同；约束值用于验证纠正是否真正进入候选图。"""
    return GoalContract(
        scope=SCOPE,
        goal_id=goal_id,
        goal_revision=2,
        plan_revision=2,
        effect_version=1,
        execution_generation=1,
        intent=intent,
        purpose=purpose,
        description="合成目标 " + goal_id,
        source_ref=SourceRef("source-original", SCOPE.epoch, 0, 8),
        object_bindings={},
        constraints={"budget_max_cents": 10000},
        supersedes=(),
        incomplete_items=("remaining",),
        predicate_id="store_candidates_match" if purpose == "query" else "order_created",
        expected_effect="read_candidates" if purpose == "query" else "create_order",
        node_ids=node_ids,
    )


def goal(value: GoalContract) -> DAGGoal:
    """把私有合同映射为计划目标；模型不得借修订改变 intent 或 purpose。"""
    return DAGGoal(value.goal_id, value.description, "合成目标原文", "planned", value.intent, value.purpose)


def plan(contracts: tuple[GoalContract, ...], tasks: tuple[DAGTask, ...], plan_id: str = "plan-original") -> DAGPlan:
    """建立可比较的原计划或候选计划。"""
    return DAGPlan(plan_id, "synthetic-model", "residual-test-r1", tasks, tuple(goal(item) for item in contracts))


def evidence(value: GoalContract, node_id: str, tool: str, *, committed: bool = False) -> EvidenceRecord:
    """构造已核验安全证据；提交事实只使用固定 receipt_committed 标志。"""
    from goals.recovery import argument_fingerprint

    arguments = {"quoteId": "quote-a", "confirmationGrantId": "grant-a"} if committed else {"maxPriceCents": 10000}
    return EvidenceRecord(
        scope=SCOPE,
        goal_id=value.goal_id,
        node_id=node_id,
        tool_name=tool,
        run_id="run-original",
        turn_id="turn-original",
        execution_key_hash="1" * 64,
        argument_digest=argument_fingerprint(arguments),
        result_ref="checkpoint:" + "2" * 64,
        goal_revision=2,
        execution_generation=1,
        source_revision=2,
        result_revision=1,
        captured_at=NOW,
        facts={"receipt_committed": True, "order_id": "order-a"} if committed else {"query_completed": True},
    )


def correction(goal_ids: tuple[str, ...], **changes):
    """延迟导入待实现类型，使本文件在红测阶段明确指出缺少生产模块。"""
    from goals.residual import GoalCorrection

    return GoalCorrection(
        source_ref=SourceRef("source-correction", SCOPE.epoch, 0, 7),
        goal_ids=goal_ids,
        changed_constraints=changes,
    )


def test_gr_s19_renamed_committed_write_and_deleted_goal_are_rejected():
    """GR-S19：换节点名不能重放已提交写，候选也不能悄悄删掉原目标。"""
    from goals.residual import ResidualPlanError, ResidualPlanner

    purchase = contract("goal-order", ("write-order",), intent="group_buy_order", purpose="purchase")
    lookup = contract("goal-read", ("read-store",))
    original = plan(
        (purchase, lookup),
        (
            DAGTask("write-order", "group_buy_order", "create_group_buy_order", {"quoteId": "quote-a", "confirmationGrantId": "grant-a"}, requires_confirmation=True, goal_ids=("goal-order",)),
            DAGTask("read-store", "store_recommendation", "search_stores", {"maxPriceCents": 10000}, goal_ids=("goal-read",)),
        ),
    )
    renamed = plan(
        (purchase, lookup),
        (
            DAGTask("renamed-write", "group_buy_order", "create_group_buy_order", {"quoteId": "quote-a", "confirmationGrantId": "grant-a"}, requires_confirmation=True, goal_ids=("goal-order",)),
            original.tasks[1],
        ),
        "plan-renamed",
    )
    planner = ResidualPlanner(registry())
    with pytest.raises(ResidualPlanError) as replay:
        planner.build(original, (purchase, lookup), (evidence(purchase, "write-order", "create_group_buy_order", committed=True),), candidate=renamed)
    assert replay.value.code == "committed_write_replay"

    deleted = DAGPlan("plan-deleted", "synthetic-model", "residual-test-r1", (original.tasks[0],), (goal(purchase),))
    with pytest.raises(ResidualPlanError) as missing:
        planner.build(original, (purchase, lookup), (), candidate=deleted)
    assert missing.value.code == "goal_deleted"


def test_gr_s13_correction_cannot_rewrite_committed_goal_object():
    """GR-S13：已建单目标的对象或条件纠正只能说明边界，不能生成同目标第二笔写。"""
    from goals.residual import ResidualPlanError, ResidualPlanner

    purchase = contract("goal-order", ("write-order",), intent="group_buy_order", purpose="purchase")
    original = plan((purchase,), (DAGTask("write-order", "group_buy_order", "create_group_buy_order", {"quoteId": "quote-a", "confirmationGrantId": "grant-a"}, requires_confirmation=True, goal_ids=(purchase.goal_id,)),))
    with pytest.raises(ResidualPlanError) as caught:
        ResidualPlanner(registry()).build(
            original,
            (purchase,),
            (evidence(purchase, "write-order", "create_group_buy_order", committed=True),),
            correction=correction((purchase.goal_id,), budget_max_cents=8000),
        )
    assert caught.value.code == "committed_goal_immutable"
    assert caught.value.committed_anchor_ids == ("write-order",)


def test_gr_s19_cross_goal_dependency_and_missing_correction_source_are_rejected():
    """GR-S19/12：不相交目标不能互借依赖；纠正没有可信原文来源时不能修改计划。"""
    from goals.residual import GoalCorrection, ResidualPlanError, ResidualPlanner

    first = contract("goal-a", ("read-a",))
    second = contract("goal-b", ("read-b",))
    original = plan(
        (first, second),
        (
            DAGTask("read-a", first.intent, "search_stores", {"maxPriceCents": 10000}, goal_ids=(first.goal_id,)),
            DAGTask("read-b", second.intent, "get_store_detail", {"query": "store-b"}, goal_ids=(second.goal_id,)),
        ),
    )
    cross = replace(original, plan_id="plan-cross", tasks=(original.tasks[0], replace(original.tasks[1], depends_on=("read-a",))))
    with pytest.raises(ResidualPlanError) as dependency:
        ResidualPlanner(registry()).build(original, (first, second), (), candidate=cross)
    assert dependency.value.code == "cross_goal_dependency"

    no_source = GoalCorrection(source_ref=None, goal_ids=(first.goal_id,), changed_constraints={"budget_max_cents": 8000})
    with pytest.raises(ResidualPlanError) as source:
        ResidualPlanner(registry()).build(original, (first, second), (), correction=no_source)
    assert source.value.code == "correction_source_missing"


def test_gr_s30_shared_read_invalidates_all_consumers_but_reuses_independent_branch():
    """GR-S30：共享读取受纠正影响时两条消费者都失效，独立读取证据继续复用。"""
    from goals.residual import ResidualPlanner

    first = contract("goal-a", ("shared", "consume-a"))
    second = contract("goal-b", ("shared", "consume-b"))
    third = contract("goal-c", ("independent",))
    tasks = (
        DAGTask("shared", first.intent, "search_stores", {"maxPriceCents": 10000}, goal_ids=(first.goal_id, second.goal_id)),
        DAGTask("consume-a", first.intent, "get_store_detail", {"query": "a"}, ("shared",), goal_ids=(first.goal_id,)),
        DAGTask("consume-b", second.intent, "get_store_detail", {"query": "b"}, ("shared",), goal_ids=(second.goal_id,)),
        DAGTask("independent", third.intent, "search_stores", {"maxPriceCents": 5000}, goal_ids=(third.goal_id,)),
    )
    current = plan((first, second, third), tasks)
    records = tuple(evidence(item, node, next(task.tool for task in tasks if task.task_id == node)) for item, node in (
        (first, "shared"), (first, "consume-a"), (second, "consume-b"), (third, "independent")
    ))
    result = ResidualPlanner(registry()).build(
        current,
        (first, second, third),
        records,
        correction=correction((first.goal_id,), budget_max_cents=8000),
    )
    assert set(result.invalidated_node_ids) == {"shared", "consume-a", "consume-b"}
    assert result.reused_node_ids == ("independent",)
    assert next(task for task in result.plan.tasks if task.task_id == "shared").arguments["maxPriceCents"] == 8000


def test_gr_s20_residual_model_is_called_once_only_when_deterministic_mapping_is_impossible():
    """GR-S20：新约束现有图无法表达时至多调用一次模型；合法候选仍须经过整图校验。"""
    import asyncio

    from goals.residual import ResidualPlanner

    first = contract("goal-a", ("read-a",))
    second = contract("goal-b", ("read-b",))
    current = plan(
        (first, second),
        (
            DAGTask("read-a", first.intent, "search_stores", {"maxPriceCents": 10000}, goal_ids=(first.goal_id,)),
            DAGTask("read-b", second.intent, "search_stores", {"maxPriceCents": 6000}, goal_ids=(second.goal_id,)),
        ),
    )
    calls = []

    async def propose():
        """模拟唯一一次受约束建议；只改变目标甲已有读取，不扩展目标或工具。"""
        calls.append("model")
        return replace(
            current,
            plan_id="plan-model-once",
            tasks=(replace(current.tasks[0], task_id="read-a-replanned",
                arguments={"maxPriceCents": 10000, "facility": "包间"}), current.tasks[1]),
        )

    result = asyncio.run(ResidualPlanner(registry()).replan(
        current,
        (first, second),
        (),
        correction((first.goal_id,), facility="包间"),
        propose,
    ))
    assert calls == ["model"] and result.model_attempts == 1
    assert result.plan.tasks[0].arguments["facility"] == "包间"
    assert result.contracts[0].node_ids == ("read-a-replanned",)


def test_gr_s20_model_timeout_preserves_original_evidence_and_committed_anchor():
    """GR-S20：模型超时只拒绝新图；已提交锚点和原安全证据仍随异常返回。"""
    import asyncio

    from goals.residual import ResidualPlanError, ResidualPlanner

    purchase = contract("goal-order", ("write-order",), intent="group_buy_order", purpose="purchase")
    lookup = contract("goal-read", ("read-store",))
    current = plan(
        (purchase, lookup),
        (
            DAGTask("write-order", purchase.intent, "create_group_buy_order", {"quoteId": "quote-a", "confirmationGrantId": "grant-a"}, requires_confirmation=True, goal_ids=(purchase.goal_id,)),
            DAGTask("read-store", lookup.intent, "search_stores", {"maxPriceCents": 10000}, goal_ids=(lookup.goal_id,)),
        ),
    )
    records = (evidence(purchase, "write-order", "create_group_buy_order", committed=True), evidence(lookup, "read-store", "search_stores"))

    async def timeout():
        """模拟单次 Planner 超时；不存在第二次隐式调用。"""
        raise TimeoutError("synthetic timeout")

    with pytest.raises(ResidualPlanError) as caught:
        asyncio.run(ResidualPlanner(registry()).replan(
            current,
            (purchase, lookup),
            records,
            correction((lookup.goal_id,), facility="包间"),
            timeout,
        ))
    assert caught.value.code == "residual_model_failed"
    assert caught.value.committed_anchor_ids == ("write-order",)
    assert caught.value.preserved_evidence == records
