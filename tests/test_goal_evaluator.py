"""GR-03 目标完成判定金标：节点完成、HTTP 成功或普通文案都不能替代业务证据。"""

from datetime import datetime, timezone

from dag.models import DAGTaskResult
from goals.evaluator import aggregate_outcomes, evaluate_goals
from goals.models import (
    AggregateStatus,
    EvidenceRecord,
    GoalContract,
    GoalScope,
    GoalStatus,
    SourceRef,
)


NOW = datetime(2026, 10, 16, 0, 0, tzinfo=timezone.utc)
SCOPE = GoalScope("user-1", "session-1", "epoch-1", "task-1")


def contract(
    predicate: str,
    *,
    goal_id: str = "goal-1",
    intent: str = "store_recommendation",
    purpose: str = "query",
    objects: dict | None = None,
    constraints: dict | None = None,
    node_id: str = "node-1",
    expected_effect: str = "read",
) -> GoalContract:
    """构造来源、版本和节点归属完整的合成合同，单测只覆盖显式改变的字段。"""
    return GoalContract(
        scope=SCOPE,
        goal_id=goal_id,
        goal_revision=2,
        plan_revision=3,
        effect_version=0,
        execution_generation=1,
        intent=intent,
        purpose=purpose,
        description="合成目标",
        source_ref=SourceRef("source-1", "epoch-1", 0, 4),
        object_bindings=objects or {},
        constraints=constraints or {},
        supersedes=(),
        incomplete_items=("result",),
        predicate_id=predicate,
        expected_effect=expected_effect,
        node_ids=(node_id,),
    )


def evidence(
    facts: dict,
    *,
    goal_id: str = "goal-1",
    node_id: str = "node-1",
    tool: str = "search_stores",
) -> EvidenceRecord:
    """构造同目标、同修订且仍在 TTL 内的可信工具证据。"""
    return EvidenceRecord(
        scope=SCOPE,
        goal_id=goal_id,
        node_id=node_id,
        tool_name=tool,
        run_id="run-1",
        turn_id="turn-1",
        execution_key_hash="a" * 64,
        argument_digest="b" * 64,
        result_ref="result-1",
        goal_revision=2,
        execution_generation=1,
        source_revision=1,
        result_revision=1,
        captured_at=NOW,
        facts=facts,
    )


def test_gr_s01_completed_node_or_http_200_without_evidence_is_not_satisfied():
    """GR-S01 负例：执行框架完成只表示调用结束，缺少可核业务结果仍须补证。"""
    goal = contract("store_candidates_match", constraints={"city": "上海"})
    nodes = {"node-1": DAGTaskResult("node-1", "completed", output={"statusCode": 200})}

    outcome = evaluate_goals((goal,), (), nodes, NOW)[0]

    assert outcome.status == GoalStatus.WAITING_INPUT
    assert outcome.reason_code == "evidence_missing"


def test_gr_s01_verified_object_and_every_supported_constraint_satisfy_goal():
    """GR-S01 正例：真实候选、对象归属和每个受支持限制都匹配后才可完成。"""
    goal = contract(
        "store_candidates_match",
        constraints={"city": "上海", "budget_max_cents": 10000, "query_mode": "find_match"},
    )
    record = evidence(
        {
            "query_completed": True,
            "candidate_ids": ["store-1"],
            "objects": {"store_id": "store-1"},
            "verified_constraints": {"city": "上海", "budget_max_cents": 10000},
            "resource": {"resource_type": "store", "resource_id": "store-1", "title": "合成门店"},
        }
    )

    outcome = evaluate_goals((goal,), (record,), {}, NOW)[0]

    assert outcome.status == GoalStatus.SATISFIED
    assert set(outcome.completed_condition_labels) >= {"city", "budget_max_cents", "candidate_found"}


def test_gr_s18_wrong_object_and_unverified_condition_remain_missing():
    """GR-S18：列表命中另一个门店或后端未返回所问字段时，不得用普通成功结果补齐。"""
    goal = contract(
        "requested_store_fields",
        intent="store_info",
        objects={"store_id": "store-a"},
        constraints={"requested_fields": ["address", "parking"]},
    )
    record = evidence(
        {
            "query_completed": True,
            "objects": {"store_id": "store-b"},
            "fields": {"address": "合成地址"},
        },
        tool="get_store_detail",
    )

    outcome = evaluate_goals((goal,), (record,), {}, NOW)[0]

    assert outcome.status == GoalStatus.WAITING_INPUT
    assert set(outcome.missing_condition_labels) >= {"store_id", "parking"}


def test_gr_s17_authoritative_empty_query_and_find_match_have_different_outcomes():
    """GR-S17：查有无可以由权威空集合完成，寻找符合对象必须提示调整条件。"""
    empty = evidence(
        {
            "query_completed": True,
            "candidate_ids": [],
            "objects": {},
            "verified_constraints": {},
        }
    )
    existence = contract("store_candidates_match", constraints={"query_mode": "existence"})
    find_match = contract("store_candidates_match", constraints={"query_mode": "find_match"})

    existence_outcome = evaluate_goals((existence,), (empty,), {}, NOW)[0]
    find_outcome = evaluate_goals((find_match,), (empty,), {}, NOW)[0]

    assert existence_outcome.status == GoalStatus.SATISFIED
    assert existence_outcome.reason_code == "authoritative_empty_result"
    assert find_outcome.status == GoalStatus.WAITING_INPUT
    assert find_outcome.reason_code == "no_matching_candidate"


def test_gr_s16_refund_application_receipt_does_not_prove_money_received():
    """GR-S16：原申请回执只证明已申请；到账目标因无专用查询能力必须明确不支持。"""
    record = evidence(
        {
            "objects": {"voucher_id": "voucher-1"},
            "receipt_committed": True,
            "refund_request_id": "refund-request-1",
            "resource": {"resource_type": "refund", "resource_id": "refund-request-1", "status": "PENDING"},
        },
        tool="request_refund",
    )
    submitted = contract(
        "refund_application_submitted",
        intent="refund_after_sale",
        purpose="apply_refund",
        objects={"voucher_id": "voucher-1"},
        constraints={"desired_outcome": "application_submitted"},
        expected_effect="refund_application",
    )
    received = contract(
        "refund_application_submitted",
        intent="refund_after_sale",
        purpose="apply_refund",
        objects={"voucher_id": "voucher-1"},
        constraints={"desired_outcome": "refund_received"},
        expected_effect="refund_received",
    )

    submitted_outcome = evaluate_goals((submitted,), (record,), {}, NOW)[0]
    received_outcome = evaluate_goals((received,), (record,), {}, NOW)[0]

    assert submitted_outcome.status == GoalStatus.SATISFIED
    assert received_outcome.status == GoalStatus.UNSUPPORTED
    assert received_outcome.reason_code == "refund_received_unsupported"


def test_gr_s34_historical_order_creation_does_not_prove_current_payment_state():
    """GR-S34：订单创建事实永久保留，但不能替代支付目标所需的当前订单状态。"""
    goal = contract(
        "order_paid",
        intent="group_buy_order",
        purpose="pay",
        objects={"order_id": "order-1"},
        expected_effect="payment",
    )
    created = evidence(
        {
            "objects": {"order_id": "order-1"},
            "receipt_committed": True,
            "order_id": "order-1",
            "order_status": "CREATED",
        },
        tool="create_group_buy_order",
    )

    outcome = evaluate_goals((goal,), (created,), {}, NOW)[0]

    assert outcome.status == GoalStatus.BLOCKED_DEPENDENCY
    assert outcome.reason_code == "current_qualification_missing"


def test_gr_s02_omitted_goal_prevents_all_satisfied_aggregate():
    """GR-S02：两个保留目标中任一个缺证，整组不能因另一个目标完成而宣称全部完成。"""
    first = contract("grounded_faq_answer", intent="faq", purpose="explain", goal_id="goal-a")
    second = contract("grounded_faq_answer", intent="faq", purpose="explain", goal_id="goal-b", node_id="node-2")
    record = evidence(
        {"query_completed": True, "grounded": True, "answer": "合成答案"},
        goal_id="goal-a",
        tool="query_faq",
    )

    outcomes = evaluate_goals((first, second), (record,), {}, NOW)
    payload = aggregate_outcomes(outcomes)

    assert [item.status for item in outcomes] == [GoalStatus.SATISFIED, GoalStatus.WAITING_INPUT]
    assert payload.aggregate_status == AggregateStatus.WAITING_INPUT
