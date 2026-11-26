"""GR-03 十三类目标规则：完成依据、缺失动作、纠正保留项和工具范围必须同时冻结。"""

from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from intent.models import INTENT_NAMES
from goals.evaluator import aggregate_outcomes, evaluate_goals
from goals.models import EvidenceRecord, GoalContract, GoalScope, GoalStatus, SourceRef, AggregateStatus
from goals.policy import allowed_tools_for, goal_rule


ROOT = Path(__file__).resolve().parents[1]
MATRIX = yaml.safe_load(
    (ROOT / "tests/fixtures/goal-recovery/intent13_matrix.yaml").read_text(encoding="utf-8")
)["intents"]
NOW = datetime(2026, 10, 16, 0, 0, tzinfo=timezone.utc)
SCOPE = GoalScope("user-intent13", "session-intent13", "epoch-intent13", "task-intent13")


# 九类可执行业务意图各取一个代表性 purpose/predicate；多阶段写入的额外边界由 evaluator 专项用例覆盖。
BUSINESS_CASES = (
    (
        "store_recommendation",
        "query",
        "store_candidates_match",
        "search_stores",
        {},
        {"query_mode": "find_match"},
        {"query_completed": True, "candidate_ids": ["store-1"], "objects": {}, "verified_constraints": {}},
    ),
    (
        "deal_recommendation",
        "query",
        "deal_candidates_match",
        "list_deal_packages",
        {},
        {"query_mode": "find_match"},
        {"query_completed": True, "candidate_ids": ["deal-1"], "objects": {}, "verified_constraints": {}},
    ),
    (
        "store_info",
        "query",
        "requested_store_fields",
        "get_store_detail",
        {"store_id": "store-1"},
        {"requested_fields": ["address"]},
        {"query_completed": True, "objects": {"store_id": "store-1"}, "fields": {"address": "合成地址"}},
    ),
    (
        "review_query",
        "query",
        "verified_review_query",
        "search_reviews",
        {"store_id": "store-1"},
        {},
        {"query_completed": True, "objects": {"store_id": "store-1"}, "verified_constraints": {}, "reviews": []},
    ),
    (
        "group_buy_order",
        "query",
        "owned_order_query",
        "list_user_orders",
        {},
        {},
        {"query_completed": True, "owned": True, "objects": {}, "verified_constraints": {}, "order_ids": ["order-1"]},
    ),
    (
        "coupon",
        "query",
        "owned_coupon_query",
        "query_coupon",
        {},
        {},
        {"query_completed": True, "owned": True, "objects": {}, "verified_constraints": {}, "coupon_ids": ["coupon-1"]},
    ),
    (
        "refund_after_sale",
        "apply_refund",
        "refund_application_submitted",
        "request_refund",
        {"voucher_id": "voucher-1"},
        {"desired_outcome": "application_submitted"},
        {"receipt_committed": True, "objects": {"voucher_id": "voucher-1"}, "refund_request_id": "refund-1"},
    ),
    (
        "complaint",
        "submit_complaint",
        "complaint_submitted",
        "submit_complaint",
        {"order_id": "order-1"},
        {},
        {"receipt_committed": True, "objects": {"order_id": "order-1"}, "complaint_ticket_id": "ticket-1"},
    ),
    (
        "faq",
        "explain",
        "grounded_faq_answer",
        "query_faq",
        {},
        {},
        {"query_completed": True, "grounded": True, "answer": "合成答案"},
    ),
)


def _contract(intent, purpose, predicate, objects, constraints) -> GoalContract:
    """为十三类行为矩阵构造同一可信 scope 下的当前修订合同。"""
    return GoalContract(
        scope=SCOPE,
        goal_id=f"goal-{intent}",
        goal_revision=2,
        plan_revision=1,
        effect_version=0,
        execution_generation=1,
        intent=intent,
        purpose=purpose,
        description=f"{intent} 合成目标",
        source_ref=SourceRef(f"source-{intent}", "epoch-intent13", 0, 4),
        object_bindings=objects,
        constraints=constraints,
        supersedes=(f"source-{intent}-old",),
        incomplete_items=("result",),
        predicate_id=predicate,
        expected_effect=f"effect-{intent}",
        node_ids=(f"node-{intent}",),
    )


def _evidence(goal: GoalContract, tool: str, facts: dict, *, revision: int = 2) -> EvidenceRecord:
    """构造工具白名单内的当前或纠正前证据，用于验证 revision 隔离。"""
    return EvidenceRecord(
        scope=SCOPE,
        goal_id=goal.goal_id,
        node_id=goal.node_ids[0],
        tool_name=tool,
        run_id="run-intent13",
        turn_id="turn-intent13",
        execution_key_hash="c" * 64,
        argument_digest="d" * 64,
        result_ref=f"result-{goal.intent}-{revision}",
        goal_revision=revision,
        execution_generation=1,
        source_revision=1,
        result_revision=1,
        captured_at=NOW,
        facts=facts,
    )


@pytest.mark.parametrize("intent", INTENT_NAMES)
def test_gr_s29_every_intent_freezes_completion_missing_correction_and_tools(intent):
    """GR-S29：十三类每一类都必须同时定义四类事实保留、澄清条件和受控工具集合。"""
    expected = MATRIX[intent]
    rule = goal_rule(intent)

    assert rule.business_goal is expected["business_goal"]
    assert rule.completion_basis == expected["satisfied_by"]
    assert rule.missing_action == expected["missing_action"]
    assert rule.allowed_tools == frozenset(expected["tools"])
    assert rule.preserved_facts == ("objects", "constraints", "corrections", "incomplete_items")
    assert rule.clarify_when
    assert rule.correction_policy


@pytest.mark.parametrize("intent", ("greeting", "chitchat", "out_of_scope", "composite"))
def test_non_executable_or_aggregate_intents_never_receive_global_business_tools(intent):
    """非业务对话和 composite 入口没有全局工具并集，子目标必须使用自身 intent/purpose。"""
    rule = goal_rule(intent)

    assert rule.allowed_tools == frozenset()
    assert allowed_tools_for(intent, None) == frozenset()


def test_store_recommendation_deal_package_tool_requires_explicit_deal_condition():
    """选店目标只有明确套餐条件时才允许读取套餐，防止把选店静默扩大成套餐推荐。"""
    without_condition = allowed_tools_for("store_recommendation", "query")
    with_condition = allowed_tools_for(
        "store_recommendation", "query", conditions=("specified_deal_condition",)
    )

    assert "list_deal_packages" not in without_condition
    assert "list_deal_packages" in with_condition


@pytest.mark.parametrize(
    "intent,purpose,allowed,denied",
    (
        ("group_buy_order", "query", "get_order_detail", "create_group_buy_order"),
        ("group_buy_order", "purchase", "create_group_buy_order", "pay_mock_order"),
        ("group_buy_order", "pay", "pay_mock_order", "create_group_buy_order"),
        ("refund_after_sale", "prepare_refund", "prepare_refund", "request_refund"),
        ("refund_after_sale", "apply_refund", "request_refund", "prepare_refund"),
        ("complaint", "prepare_complaint", "prepare_complaint", "submit_complaint"),
        ("complaint", "submit_complaint", "submit_complaint", "prepare_complaint"),
    ),
)
def test_write_and_prepare_tools_stay_in_their_exact_purpose(intent, purpose, allowed, denied):
    """准备、提交和支付不能共享工具权限，目标完成判定也不能签发跨阶段业务授权。"""
    tools = allowed_tools_for(intent, purpose)

    assert allowed in tools
    assert denied not in tools


def test_unknown_intent_or_purpose_fails_closed():
    """模型或客户端提供未知枚举时返回空工具集，不能落入全量工具兜底。"""
    assert allowed_tools_for("invented_intent", "query") == frozenset()
    assert allowed_tools_for("refund_after_sale", "invented_purpose") == frozenset()


@pytest.mark.parametrize(
    "intent,purpose,predicate,tool,objects,constraints,facts",
    BUSINESS_CASES,
    ids=[case[0] for case in BUSINESS_CASES],
)
def test_every_executable_intent_requires_current_owned_evidence(
    intent, purpose, predicate, tool, objects, constraints, facts
):
    """九类业务意图逐类验证：当前证据完成、缺证停下、纠正前证据失效、工具属于本类。"""
    goal = _contract(intent, purpose, predicate, objects, constraints)
    current = _evidence(goal, tool, facts)
    stale_after_correction = _evidence(goal, tool, facts, revision=1)

    completed = evaluate_goals((goal,), (current,), {}, NOW)[0]
    missing = evaluate_goals((goal,), (), {}, NOW)[0]
    corrected = evaluate_goals((goal,), (stale_after_correction,), {}, NOW)[0]

    assert completed.status == GoalStatus.SATISFIED
    assert missing.status == GoalStatus.WAITING_INPUT
    # 读取在纠正后失效；已提交申请/工单是不可删除历史事实，同一对象仍保持完成。
    expected_after_correction = GoalStatus.SATISFIED if tool in {"request_refund", "submit_complaint"} else GoalStatus.WAITING_INPUT
    assert corrected.status == expected_after_correction
    conditions = ("specified_deal_condition",) if intent == "store_recommendation" else ()
    assert tool in allowed_tools_for(intent, purpose, conditions=conditions)


@pytest.mark.parametrize("intent", ("greeting", "chitchat", "out_of_scope"))
def test_non_business_intents_complete_as_dialogue_without_creating_goal_execution(intent):
    """三类非业务意图以回应或边界说明结束，不创建业务目标，也不消费原任务四类事实。"""
    rule = goal_rule(intent)

    assert rule.business_goal is False
    assert rule.completion_basis in {"response", "boundary"}
    assert rule.preserved_facts == ("objects", "constraints", "corrections", "incomplete_items")
    assert allowed_tools_for(intent, next(iter(rule.purposes))) == frozenset()


def test_composite_completion_is_child_outcome_aggregation_without_recursive_tools():
    """composite 只聚合来源明确的子目标；全部子目标满足才输出全部完成。"""
    first_case = BUSINESS_CASES[0]
    second_case = BUSINESS_CASES[-1]
    first = _contract(*first_case[:3], first_case[4], first_case[5])
    second = _contract(*second_case[:3], second_case[4], second_case[5])
    first_record = _evidence(first, first_case[3], first_case[6])
    second_record = _evidence(second, second_case[3], second_case[6])

    outcomes = evaluate_goals((first, second), (first_record, second_record), {}, NOW)
    aggregate = aggregate_outcomes(outcomes)

    assert aggregate.aggregate_status == AggregateStatus.ALL_SATISFIED
    assert allowed_tools_for("composite", None) == frozenset()
