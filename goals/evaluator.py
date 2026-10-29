"""GR-03 确定性目标完成评价器。

评价按来源归属、对象与限制、时效、固定判据、聚合的顺序执行。模块只处理传入的不可变合同、
安全证据和节点结果，不导入模型、网络、数据库或文件系统，因此重复调用没有外部副作用。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
import re
from typing import Any, Mapping, Sequence

from dag.models import DAGTaskResult
from goals.models import (
    AggregateStatus,
    EvidenceError,
    EvidenceRecord,
    GoalContract,
    GoalOutcome,
    GoalOutcomePayload,
    GoalStatus,
    PublicGoalResourceSummary,
    RecoveryAction,
)
from goals.policy import allowed_tools_for, goal_rule, predicate_allowed


PUBLIC_READ_TTL_SECONDS = 60
OWNED_READ_TTL_SECONDS = 15
OWNED_READ_TOOLS = frozenset(("list_user_orders", "get_order_detail", "list_user_vouchers", "query_coupon"))
WRITE_PREDICATES = frozenset(("order_created", "order_paid", "refund_application_submitted", "complaint_submitted"))
WRITE_TOOLS = frozenset(("create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"))
RESERVED_CONSTRAINTS = frozenset(("query_mode", "requested_fields", "desired_outcome"))


@dataclass(frozen=True)
class _Decision:
    """评价器内部结果；统一转换为公开 DTO，避免 predicate 各自拼接不同字段。"""

    status: GoalStatus
    reason: str
    completed: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    actions: tuple[RecoveryAction, ...] = ()
    resource: PublicGoalResourceSummary | None = None


def _decision(
    status: GoalStatus,
    reason: str,
    *,
    completed: Sequence[str] = (),
    missing: Sequence[str] = (),
    actions: Sequence[RecoveryAction] = (),
    resource: PublicGoalResourceSummary | None = None,
) -> _Decision:
    """去重并稳定内部标签顺序，防止相同缺项在公开投影中重复出现。"""
    return _Decision(
        status=status,
        reason=reason,
        completed=tuple(dict.fromkeys(completed)),
        missing=tuple(dict.fromkeys(missing)),
        actions=tuple(dict.fromkeys(actions)),
        resource=resource,
    )


def _resource(facts: Mapping[str, Any]) -> PublicGoalResourceSummary | None:
    """只从固定安全字段构造资源摘要；完整工具正文、grant 和执行键不会进入公开结果。"""
    raw = facts.get("resource")
    if not isinstance(raw, Mapping):
        return None
    allowed = {
        "resourceType": raw.get("resource_type"),
        "resourceId": raw.get("resource_id"),
        "title": raw.get("title"),
        "status": raw.get("status"),
        "amountCents": raw.get("amount_cents"),
    }
    try:
        return PublicGoalResourceSummary.model_validate(allowed)
    except ValueError:
        return None


def _structurally_owned(contract: GoalContract, record: EvidenceRecord) -> bool:
    """核对完整 scope、goal、节点、修订和代次，任何一项不符都不能参与当前判定。"""
    # 条件名本身来自已验证合同；值可以是布尔、文本或结构化限制，不能只识别 ``True``。
    conditions = tuple(contract.constraints)
    # 已提交写是不可删除历史锚点，可跨后续修订/代次继续证明“曾提交”；读取和准备必须精确同版本。
    committed_write = record.tool_name in WRITE_TOOLS and record.facts.get("receipt_committed") is True
    tool_allowed = record.tool_name in allowed_tools_for(contract.intent, contract.purpose, conditions=conditions)
    # 支付目的不能再次调用建单工具，但可读取原建单回执作为依赖锚点；证据许可与执行许可必须分开。
    historical_dependency = (
        contract.intent == "group_buy_order"
        and contract.purpose == "pay"
        and record.tool_name == "create_group_buy_order"
        and committed_write
    )
    # 执行许可仍由原目的策略和独立支付确认决定；这里仅允许已校验购买支付图评价其支付结果。
    # 错误证据也必须参与，防止排除支付失败后仅凭建单回执宣称整条链成功。
    purchase_payment = (contract.intent=='group_buy_order' and contract.purpose=='purchase'
        and contract.constraints.get('desired_outcome')=='order_paid' and record.tool_name=='pay_mock_order')
    version_owned = (
        record.goal_revision <= contract.goal_revision
        and record.execution_generation <= contract.execution_generation
        if committed_write
        else record.goal_revision == contract.goal_revision
        and record.execution_generation == contract.execution_generation
    )
    return (
        record.scope == contract.scope
        and record.goal_id == contract.goal_id
        and record.node_id in contract.node_ids
        and (tool_allowed or historical_dependency or purchase_payment)
        and version_owned
    )


def _expired(record: EvidenceRecord, now: datetime) -> bool:
    """准备凭证用服务端 expiresAt；读取按公共 60 秒或本人资格 15 秒 TTL 判定。"""
    # 已提交业务事实不按读取 TTL 过期；后续资格另由新的只读证据判断。
    if record.tool_name in WRITE_TOOLS and record.facts.get("receipt_committed") is True:
        return False
    if record.captured_at > now:
        return True
    if record.expires_at is not None:
        return now > record.expires_at
    if record.error_class != EvidenceError.NONE:
        return False
    ttl = OWNED_READ_TTL_SECONDS if record.tool_name in OWNED_READ_TOOLS else PUBLIC_READ_TTL_SECONDS
    return (now - record.captured_at).total_seconds() > ttl


def _missing_objects(contract: GoalContract, facts: Mapping[str, Any]) -> tuple[str, ...]:
    """逐项比对合同对象与后端核验对象；同类型的另一个 ID 仍视为缺失。"""
    objects = facts.get("objects")
    if not isinstance(objects, Mapping):
        objects = {}
    return tuple(key for key, expected in contract.object_bindings.items() if objects.get(key) != expected)


def _resolve_object_references(contract: GoalContract, usable: Sequence[EvidenceRecord], latest: EvidenceRecord) -> GoalContract:
    """把合同中的直接对象引用解析为同目标前置证据的公开ID，仅生成本次评价副本。

    调用方已核对scope、节点、目标、代次及有效期；本步骤仍要求字段类型一致、来源节点唯一，
    并禁止用被评价节点自己的结果证明自己选对对象。缺失或非法引用保留原值，后续严格比较必然拒绝。
    不能忽略未解析对象、采信模型补值，或把当前支付回执反向写成原建单身份。
    """
    fields={'store_id':'storeId','deal_id':'dealId','order_id':'orderId','voucher_id':'voucherId'}
    resolved=dict(contract.object_bindings)
    for key,expected in contract.object_bindings.items():
        match=re.fullmatch(r'\$\{([A-Za-z0-9_-]+)\.([A-Za-z0-9_]+)\}',expected) if isinstance(expected,str) else None
        if not match or fields.get(key)!=match[2] or match[1]==latest.node_id:
            continue
        # 一个前置节点只能提供一份当前有效证据；冲突证据不择优拼接，维持失败关闭。
        sources=[record for record in usable if record.node_id==match[1]]
        if len(sources)!=1:
            continue
        value=sources[0].facts.get('objects',{}).get(key)
        if isinstance(value,str) and value and not value.startswith('${'):
            resolved[key]=value
    return replace(contract,object_bindings=resolved)


def _missing_constraints(contract: GoalContract, facts: Mapping[str, Any]) -> tuple[str, ...]:
    """只接受后端明确核验且值相等的限制；保留控制字段给各 predicate 单独解释。"""
    verified = facts.get("verified_constraints")
    if not isinstance(verified, Mapping):
        verified = {}
    return tuple(
        key
        for key, expected in contract.constraints.items()
        if key not in RESERVED_CONSTRAINTS and verified.get(key) != expected
    )


def _candidate_query(contract: GoalContract, facts: Mapping[str, Any]) -> _Decision:
    """评价门店/套餐候选；权威空集合只完成“查有无”，不能完成“找符合对象”。"""
    missing = _missing_objects(contract, facts) + _missing_constraints(contract, facts)
    if missing:
        return _decision(GoalStatus.WAITING_INPUT, "conditions_unverified", missing=missing, actions=(RecoveryAction.REPLAN_REMAINING,))
    if facts.get("query_completed") is not True:
        return _decision(GoalStatus.WAITING_INPUT, "query_not_verified", missing=("query_completed",))
    candidates = facts.get("candidate_ids")
    if not isinstance(candidates, (list, tuple)) or any(not isinstance(value, str) or not value for value in candidates):
        return _decision(GoalStatus.WAITING_INPUT, "candidate_result_invalid", missing=("candidate_result",))
    completed = tuple(key for key in contract.constraints if key not in RESERVED_CONSTRAINTS)
    if not candidates:
        if contract.constraints.get("query_mode") == "existence":
            return _decision(GoalStatus.SATISFIED, "authoritative_empty_result", completed=completed + ("query_completed",))
        return _decision(
            GoalStatus.WAITING_INPUT,
            "no_matching_candidate",
            completed=completed + ("query_completed",),
            missing=("candidate_found",),
            actions=(RecoveryAction.REPLAN_REMAINING,),
        )
    return _decision(
        GoalStatus.SATISFIED,
        "goal_conditions_satisfied",
        completed=completed + ("candidate_found",),
        resource=_resource(facts),
    )


def _store_fields(contract: GoalContract, facts: Mapping[str, Any]) -> _Decision:
    """评价指定门店字段；搜索列表本身不能替代详情字段。"""
    missing_objects = _missing_objects(contract, facts)
    requested = contract.constraints.get("requested_fields")
    fields = facts.get("fields")
    if not isinstance(requested, (list, tuple)) or not requested or not isinstance(fields, Mapping):
        missing_fields = tuple(requested or ("requested_fields",))
    else:
        missing_fields = tuple(name for name in requested if not isinstance(name, str) or fields.get(name) is None)
    missing = missing_objects + missing_fields
    if missing:
        return _decision(GoalStatus.WAITING_INPUT, "requested_store_fields_missing", missing=missing, actions=(RecoveryAction.REPLAN_REMAINING,))
    return _decision(GoalStatus.SATISFIED, "requested_store_fields_verified", completed=tuple(requested), resource=_resource(facts))


def _review_query(contract: GoalContract, facts: Mapping[str, Any]) -> _Decision:
    """评价真实评价查询；权威空评价可完成查询，但对象和筛选限制仍必须匹配。"""
    missing = _missing_objects(contract, facts) + _missing_constraints(contract, facts)
    if facts.get("query_completed") is not True:
        missing += ("query_completed",)
    if missing:
        return _decision(GoalStatus.WAITING_INPUT, "review_query_unverified", missing=missing, actions=(RecoveryAction.REPLAN_REMAINING,))
    return _decision(GoalStatus.SATISFIED, "review_query_verified", completed=("review_query",), resource=_resource(facts))


def _owned_query(contract: GoalContract, facts: Mapping[str, Any], label: str) -> _Decision:
    """评价本人订单、券或 coupon 查询；必须同时有查询完成和所有权标记。"""
    missing = list(_missing_objects(contract, facts) + _missing_constraints(contract, facts))
    if facts.get("query_completed") is not True:
        missing.append("query_completed")
    if facts.get("owned") is not True:
        missing.append("ownership")
    if missing:
        return _decision(GoalStatus.WAITING_INPUT, f"{label}_unverified", missing=missing, actions=(RecoveryAction.REPLAN_REMAINING,))
    return _decision(GoalStatus.SATISFIED, f"{label}_verified", completed=(label,), resource=_resource(facts))


def _order_created(contract: GoalContract, facts: Mapping[str, Any]) -> _Decision:
    """只有原提交回执、正确对象和完整限制共同存在时，才判订单创建目标完成。"""
    missing = list(_missing_objects(contract, facts) + _missing_constraints(contract, facts))
    if facts.get("receipt_committed") is not True or not isinstance(facts.get("order_id"), str) or not facts["order_id"]:
        missing.append("order_receipt")
    if missing and facts.get("receipt_committed") is True:
        return _decision(GoalStatus.FAILED, "committed_object_conflict", missing=missing)
    if missing:
        return _decision(GoalStatus.WAITING_INPUT, "order_creation_unverified", missing=missing)
    if contract.constraints.get('desired_outcome')=='order_paid':
        # 单纯建单或尚未付款不能满足显式购买并支付的目标；同对象与数量已经在上面严格核对。
        if facts.get('payment_status') not in {'PAID','SUCCESS'}:
            return _decision(GoalStatus.WAITING_INPUT,'payment_receipt_missing',missing=('payment_receipt',))
        return _decision(GoalStatus.SATISFIED,'order_created_and_paid',completed=('order_receipt','payment_receipt'),resource=_resource(facts))
    return _decision(GoalStatus.SATISFIED, "order_created", completed=("order_receipt",), resource=_resource(facts))


def _order_paid(contract: GoalContract, facts: Mapping[str, Any]) -> _Decision:
    """订单创建是历史事实；支付目标另核原订单当前模拟支付状态。"""
    missing_objects = _missing_objects(contract, facts)
    if missing_objects:
        status = GoalStatus.FAILED if facts.get("receipt_committed") is True else GoalStatus.WAITING_INPUT
        reason = "committed_object_conflict" if status == GoalStatus.FAILED else "payment_object_mismatch"
        return _decision(status, reason, missing=missing_objects)
    if facts.get("receipt_committed") is True and facts.get("payment_status") in {"PAID", "SUCCESS"}:
        return _decision(GoalStatus.SATISFIED, "order_paid", completed=("payment_receipt",), resource=_resource(facts))
    if isinstance(facts.get("order_id"), str) or facts.get("order_status") is not None:
        return _decision(
            GoalStatus.BLOCKED_DEPENDENCY,
            "current_qualification_missing",
            completed=("order_created",),
            missing=("current_payment_state",),
            actions=(RecoveryAction.REPLAN_REMAINING,),
        )
    return _decision(GoalStatus.WAITING_INPUT, "payment_receipt_missing", missing=("payment_receipt",))


def _refund(contract: GoalContract, facts: Mapping[str, Any]) -> _Decision:
    """区分资格、准备、申请提交和到账；当前能力不能用申请回执证明到账。"""
    if contract.constraints.get("desired_outcome") == "refund_received":
        return _decision(GoalStatus.UNSUPPORTED, "refund_received_unsupported", missing=("refund_received",))
    missing_objects = _missing_objects(contract, facts)
    if missing_objects:
        status = GoalStatus.FAILED if facts.get("receipt_committed") is True else GoalStatus.WAITING_INPUT
        reason = "committed_object_conflict" if status == GoalStatus.FAILED else "refund_object_mismatch"
        return _decision(status, reason, missing=missing_objects)
    if contract.predicate_id == "refund_qualification":
        if facts.get("eligible") is True:
            return _decision(GoalStatus.SATISFIED, "refund_qualification_verified", completed=("refund_qualification",), resource=_resource(facts))
        return _decision(GoalStatus.BLOCKED_DEPENDENCY, "refund_not_eligible", missing=("refund_qualification",))
    if contract.predicate_id == "refund_prepared":
        if facts.get("preparation_valid") is True:
            return _decision(GoalStatus.WAITING_CONFIRMATION, "refund_confirmation_required", completed=("refund_prepared",))
        return _decision(GoalStatus.WAITING_INPUT, "refund_preparation_missing", missing=("refund_preparation",), actions=(RecoveryAction.REPREPARE_REMAINING,))
    if facts.get("receipt_committed") is True and isinstance(facts.get("refund_request_id"), str) and facts["refund_request_id"]:
        return _decision(GoalStatus.SATISFIED, "refund_application_submitted", completed=("refund_application",), resource=_resource(facts))
    return _decision(GoalStatus.WAITING_INPUT, "refund_receipt_missing", missing=("refund_application",))


def _complaint(contract: GoalContract, facts: Mapping[str, Any]) -> _Decision:
    """区分投诉上下文、准备与真实工单提交；工单不代表问题已经解决。"""
    missing_objects = _missing_objects(contract, facts)
    if missing_objects:
        status = GoalStatus.FAILED if facts.get("receipt_committed") is True else GoalStatus.WAITING_INPUT
        reason = "committed_object_conflict" if status == GoalStatus.FAILED else "complaint_object_mismatch"
        return _decision(status, reason, missing=missing_objects)
    if contract.predicate_id == "complaint_query":
        if facts.get("query_completed") is True:
            return _decision(GoalStatus.SATISFIED, "complaint_query_verified", completed=("complaint_query",), resource=_resource(facts))
        return _decision(GoalStatus.WAITING_INPUT, "complaint_query_missing", missing=("complaint_query",))
    if contract.predicate_id == "complaint_prepared":
        if facts.get("preparation_valid") is True:
            return _decision(GoalStatus.WAITING_CONFIRMATION, "complaint_confirmation_required", completed=("complaint_prepared",))
        return _decision(GoalStatus.WAITING_INPUT, "complaint_preparation_missing", missing=("complaint_preparation",), actions=(RecoveryAction.REPREPARE_REMAINING,))
    if facts.get("receipt_committed") is True and isinstance(facts.get("complaint_ticket_id"), str) and facts["complaint_ticket_id"]:
        return _decision(GoalStatus.SATISFIED, "complaint_submitted", completed=("complaint_ticket",), resource=_resource(facts))
    return _decision(GoalStatus.WAITING_INPUT, "complaint_receipt_missing", missing=("complaint_ticket",))


def _faq(facts: Mapping[str, Any]) -> _Decision:
    """只有带真实知识依据的非空答案才能完成 FAQ 目标。"""
    if facts.get("query_completed") is True and facts.get("grounded") is True and isinstance(facts.get("answer"), str) and facts["answer"].strip():
        return _decision(GoalStatus.SATISFIED, "faq_answer_grounded", completed=("grounded_answer",))
    return _decision(GoalStatus.WAITING_INPUT, "faq_answer_missing", missing=("grounded_answer",))


def _apply_predicate(contract: GoalContract, facts: Mapping[str, Any]) -> _Decision:
    """按受控目录分派固定 Python 函数；不存在 eval、动态导入或调用工具文本。"""
    if contract.predicate_id in {"store_candidates_match", "deal_candidates_match"}:
        return _candidate_query(contract, facts)
    if contract.predicate_id == "requested_store_fields":
        return _store_fields(contract, facts)
    if contract.predicate_id == "verified_review_query":
        return _review_query(contract, facts)
    if contract.predicate_id == "owned_order_query":
        return _owned_query(contract, facts, "owned_order_query")
    if contract.predicate_id == "owned_coupon_query":
        return _owned_query(contract, facts, "owned_coupon_query")
    if contract.predicate_id == "order_created":
        return _order_created(contract, facts)
    if contract.predicate_id == "order_paid":
        return _order_paid(contract, facts)
    if contract.predicate_id in {"refund_qualification", "refund_prepared", "refund_application_submitted"}:
        return _refund(contract, facts)
    if contract.predicate_id in {"complaint_query", "complaint_prepared", "complaint_submitted"}:
        return _complaint(contract, facts)
    if contract.predicate_id == "grounded_faq_answer":
        return _faq(facts)
    return _decision(GoalStatus.FAILED, "predicate_not_registered", missing=("valid_predicate",))


def _evaluate_contract(
    contract: GoalContract,
    evidence: Sequence[EvidenceRecord],
    node_results: Mapping[str, DAGTaskResult],
    now: datetime,
) -> _Decision:
    """按固定检查顺序评价一个目标，先处理控制/归属，再读取业务事实。"""
    if contract.cancelled:
        return _decision(GoalStatus.CANCELLED, "goal_cancelled", missing=contract.incomplete_items)
    try:
        rule = goal_rule(contract.intent)
    except ValueError:
        return _decision(GoalStatus.FAILED, "intent_not_registered", missing=("valid_intent",))
    if not rule.business_goal or contract.intent == "composite" or contract.purpose not in rule.purposes:
        return _decision(GoalStatus.FAILED, "non_executable_goal_contract", missing=("executable_child_goal",))
    if not predicate_allowed(contract.intent, contract.purpose, contract.predicate_id):
        return _decision(GoalStatus.FAILED, "predicate_not_registered", missing=("valid_predicate",))

    # 只选择完整归属匹配的证据；跨账号、goal、旧修订和旧代次均保留在审计但不参与判定。
    owned = tuple(record for record in evidence if _structurally_owned(contract, record))
    current = tuple(record for record in owned if not _expired(record, now))
    if owned and not current:
        action = RecoveryAction.REPREPARE_REMAINING if any(record.expires_at is not None for record in owned) else RecoveryAction.RETRY_READS
        return _decision(GoalStatus.RECOVERABLE, "evidence_expired", missing=("fresh_evidence",), actions=(action,))
    if any(record.error_class == EvidenceError.UNKNOWN_WRITE for record in current):
        return _decision(GoalStatus.UNKNOWN_OUTCOME, "write_outcome_unknown", missing=("original_receipt",), actions=(RecoveryAction.RECHECK_ORIGINAL,))
    if any(record.error_class == EvidenceError.TRANSIENT_READ for record in current):
        return _decision(GoalStatus.RECOVERABLE, "read_temporarily_failed", missing=("fresh_evidence",), actions=(RecoveryAction.RETRY_READS,))
    if any(record.error_class in {EvidenceError.PERMANENT_READ, EvidenceError.REJECTED_WRITE} for record in current):
        return _decision(GoalStatus.WAITING_INPUT, "operation_rejected", missing=contract.incomplete_items, actions=(RecoveryAction.REPLAN_REMAINING,))

    # 确认停点优先于普通缺证；节点状态只决定停点/故障，不能直接把 HTTP 200 变成 satisfied。
    states = tuple(node_results[node].status for node in contract.node_ids if node in node_results)
    if "waiting_confirmation" in states:
        return _decision(GoalStatus.WAITING_CONFIRMATION, "confirmation_required", missing=contract.incomplete_items)
    usable = tuple(record for record in current if record.error_class == EvidenceError.NONE)
    if not usable:
        if "blocked" in states:
            return _decision(GoalStatus.BLOCKED_DEPENDENCY, "dependency_blocked", missing=contract.incomplete_items)
        if "failed" in states:
            if contract.predicate_id in WRITE_PREDICATES:
                return _decision(GoalStatus.UNKNOWN_OUTCOME, "write_outcome_unknown", missing=("original_receipt",), actions=(RecoveryAction.RECHECK_ORIGINAL,))
            return _decision(GoalStatus.RECOVERABLE, "read_failed", missing=contract.incomplete_items, actions=(RecoveryAction.RETRY_READS,))
        return _decision(GoalStatus.WAITING_INPUT, "evidence_missing", missing=contract.incomplete_items)

    # 最新一份同归属证据作为当前事实，防止把不同时刻/不同参数的片段拼接成虚假满足。
    latest = max(usable, key=lambda record: (record.captured_at, record.result_revision, record.result_ref))
    # DAG引用是对象来源约束，不是对象ID本身；只通过已过滤的前置权威证据解析，原合同保持不变。
    return _apply_predicate(_resolve_object_references(contract,usable,latest), latest.facts)


def evaluate_goals(
    contracts: Sequence[GoalContract],
    evidence: Sequence[EvidenceRecord],
    node_results: Mapping[str, DAGTaskResult],
    now: datetime,
) -> tuple[GoalOutcome, ...]:
    """确定性评价全部合同；输入不被修改，返回顺序与合同顺序一致。"""
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("目标评价时间必须包含时区")
    goal_ids = [contract.goal_id for contract in contracts]
    if len(goal_ids) != len(set(goal_ids)):
        raise ValueError("目标身份重复")
    outcomes: list[GoalOutcome] = []
    for contract in contracts:
        decision = _evaluate_contract(contract, evidence, node_results, now)
        outcomes.append(
            GoalOutcome(
                goalId=contract.goal_id,
                description=contract.description,
                status=decision.status,
                reasonCode=decision.reason,
                resourceSummary=decision.resource,
                completedConditionLabels=decision.completed,
                missingConditionLabels=decision.missing,
                allowedActions=decision.actions,
                goalRevision=contract.goal_revision,
                planRevision=contract.plan_revision,
                effectVersion=contract.effect_version,
            )
        )
    return tuple(outcomes)


def aggregate_outcomes(outcomes: Sequence[GoalOutcome]) -> GoalOutcomePayload:
    """按未知写、补输入、确认、可恢复、终态顺序聚合，禁止空集合真值。"""
    if not outcomes:
        raise ValueError("业务目标集合不能为空")
    statuses = tuple(outcome.status for outcome in outcomes)
    retained = tuple(status for status in statuses if status != GoalStatus.CANCELLED)
    if not retained:
        aggregate = AggregateStatus.CANCELLED
    elif GoalStatus.UNKNOWN_OUTCOME in retained:
        aggregate = AggregateStatus.UNKNOWN_OUTCOME
    elif any(status in {GoalStatus.WAITING_INPUT, GoalStatus.UNSUPPORTED} for status in retained):
        aggregate = AggregateStatus.WAITING_INPUT
    elif GoalStatus.WAITING_CONFIRMATION in retained:
        aggregate = AggregateStatus.WAITING_CONFIRMATION
    elif any(status in {GoalStatus.RECOVERABLE, GoalStatus.BLOCKED_DEPENDENCY, GoalStatus.PENDING, GoalStatus.RUNNING} for status in retained):
        aggregate = AggregateStatus.RECOVERABLE
    elif all(status == GoalStatus.SATISFIED for status in retained):
        aggregate = AggregateStatus.ALL_SATISFIED
    elif GoalStatus.FAILED in retained and GoalStatus.SATISFIED not in retained:
        aggregate = AggregateStatus.FAILED
    else:
        aggregate = AggregateStatus.PARTIAL
    return GoalOutcomePayload(aggregateStatus=aggregate, outcomes=tuple(outcomes))
