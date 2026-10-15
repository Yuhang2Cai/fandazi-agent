"""AG04 目标运行协调器：在工具边界登记安全证据，并在停点前统一判定目标。

本模块连接现有 DAG 与纯目标评价器。它不调用模型、业务工具或数据库；外层
``TaskRuntime`` 负责把 ``evidence_refs`` 和公开结果放入原检查点与事务边界。
完整工具响应仍由既有检查点/大结果机制保存，本模块只抽取完成判据所需的有限事实。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from dag.models import DAGPlan, DAGTaskResult
from goals.evaluator import aggregate_outcomes, evaluate_goals
from goals.models import (
    AggregateStatus,
    EvidenceError,
    EvidenceRecord,
    GoalContract,
    GoalOutcomePayload,
    GoalProjection,
    GoalScope,
    RecoveryAction,
    SourceRef,
)
from conversation.tasks import digest
from goals.recovery import RecoveryDecision, RecoveryPolicy, argument_fingerprint
from goals.settings import load_goal_settings


WRITE_TOOLS = frozenset(("create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"))


def _identifier(row: Mapping[str, Any]) -> str | None:
    """按公开协议字段顺序读取资源 ID；不接受任意 ``id`` 以免误绑内部主键。"""
    for field in ("publicId", "storeId", "dealId", "orderId", "voucherId", "couponId"):
        value = row.get(field)
        if isinstance(value, str) and value:
            return value
    return None


def _resource(kind: str, row: Mapping[str, Any]) -> dict[str, Any] | None:
    """从已校验工具结果构造评价器允许的有限资源摘要，主动排除凭证和完整正文。"""
    resource_id = _identifier(row)
    if resource_id is None:
        return None
    title = row.get("name") or row.get("title") or row.get("dealTitle") or row.get("storeName")
    result: dict[str, Any] = {"resource_type": kind, "resource_id": resource_id}
    if isinstance(title, str) and title:
        result["title"] = title[:160]
    if isinstance(row.get("status"), str) and row["status"]:
        result["status"] = row["status"][:60]
    amount = row.get("totalCents") if row.get("totalCents") is not None else row.get("amountCents")
    if type(amount) is int and amount >= 0:
        result["amount_cents"] = amount
    return result


def _verified_constraints(contract: GoalContract, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """只登记请求参数明确承载且与合同相等的限制，不能因工具成功就假定所有条件已核验。"""
    aliases = {
        "city": "cityCode",
        "city_code": "cityCode",
        "budget_max_cents": "maxPriceCents",
        "store_id": "storeId",
        "deal_id": "dealId",
        "order_id": "orderId",
        "voucher_id": "voucherId",
        "quantity": "quantity",
        "rating": "rating",
        "status": "status",
    }
    verified: dict[str, Any] = {}
    for key, expected in contract.constraints.items():
        argument = aliases.get(key, key)
        if argument in arguments and arguments[argument] == expected:
            verified[key] = expected
    return verified


def _facts(contract: GoalContract, tool: str, arguments: Mapping[str, Any], result: Mapping[str, Any]) -> dict[str, Any]:
    """把十七类工具响应归一为固定判据事实；未知字段不会穿过该白名单。"""
    facts: dict[str, Any] = {"verified_constraints": _verified_constraints(contract, arguments)}
    # 对象既可来自工具参数，也可来自权威结果。合同仍会逐项比较，另一对象不能冒充命中。
    object_aliases = {"store_id": "storeId", "deal_id": "dealId", "order_id": "orderId", "voucher_id": "voucherId"}
    objects: dict[str, Any] = {}
    for key, field in object_aliases.items():
        value = arguments.get(field)
        if isinstance(value, str) and value:
            objects[key] = value
    facts["objects"] = objects

    if tool in {"search_stores", "list_deal_packages"}:
        field, kind = ("stores", "store") if tool == "search_stores" else ("deals", "deal")
        rows = result.get(field)
        safe_rows = rows if isinstance(rows, list) else []
        facts.update(query_completed=isinstance(rows, list), candidate_ids=[value for row in safe_rows if isinstance(row, Mapping) if (value := _identifier(row))])
        if safe_rows and isinstance(safe_rows[0], Mapping):
            facts["resource"] = _resource(kind, safe_rows[0])
    elif tool == "get_store_detail":
        row = result.get("store") if isinstance(result.get("store"), Mapping) else result
        identifier = _identifier(row)
        if identifier:
            facts["objects"]["store_id"] = identifier
        requested = contract.constraints.get("requested_fields")
        if isinstance(requested, (list, tuple)):
            facts["fields"] = {name: row.get(name) for name in requested if isinstance(name, str) and row.get(name) is not None}
        facts["resource"] = _resource("store", row)
    elif tool == "search_reviews":
        rows = result.get("reviews")
        facts["query_completed"] = isinstance(rows, list)
        if isinstance(arguments.get("storeId"), str):
            facts["objects"]["store_id"] = arguments["storeId"]
    elif tool in {"list_user_orders", "get_order_detail", "list_user_vouchers", "query_coupon"}:
        field = {"list_user_orders": "orders", "get_order_detail": "order", "list_user_vouchers": "vouchers", "query_coupon": "coupons"}[tool]
        raw = result.get(field)
        rows = raw if isinstance(raw, list) else [raw] if isinstance(raw, Mapping) else []
        facts.update(query_completed=isinstance(raw, (list, Mapping)), owned=True)
        if rows:
            kind = {"orders": "order", "order": "order", "vouchers": "voucher", "coupons": "coupon"}[field]
            facts["resource"] = _resource(kind, rows[0])
            identifier = _identifier(rows[0])
            if identifier:
                facts["objects"][kind + "_id"] = identifier
            if kind == "order":
                facts["order_id"] = identifier
                facts["order_status"] = rows[0].get("status")
    elif tool in {"create_purchase_quote", "prepare_refund", "prepare_complaint"}:
        facts["preparation_valid"] = True
    elif tool == "create_group_buy_order":
        order_id = result.get("orderId")
        facts.update(receipt_committed=isinstance(order_id, str) and bool(order_id), order_id=order_id)
        if isinstance(order_id, str) and order_id:
            facts["objects"]["order_id"] = order_id
            facts["resource"] = _resource("order", result)
    elif tool == "pay_mock_order":
        order_id = result.get("orderId") or arguments.get("orderId")
        facts.update(receipt_committed=isinstance(order_id, str) and bool(order_id), order_id=order_id, payment_status=result.get("status"))
        if isinstance(order_id, str) and order_id:
            facts["objects"]["order_id"] = order_id
            facts["resource"] = _resource("order", {**result, "orderId": order_id})
    elif tool == "request_refund":
        request_id = result.get("requestId")
        facts.update(receipt_committed=isinstance(request_id, str) and bool(request_id), refund_request_id=request_id)
        if isinstance(request_id, str) and request_id:
            facts["resource"] = _resource("refund", {"publicId": request_id, "status": result.get("status")})
    elif tool == "submit_complaint":
        ticket_id = result.get("ticketId")
        facts.update(receipt_committed=isinstance(ticket_id, str) and bool(ticket_id), complaint_ticket_id=ticket_id)
        if isinstance(ticket_id, str) and ticket_id:
            facts["resource"] = _resource("complaint", {"publicId": ticket_id, "status": result.get("status")})
    elif tool == "query_faq":
        rows = result.get("faqs")
        first = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], Mapping) else None
        facts.update(query_completed=isinstance(rows, list), grounded=first is not None, answer=first.get("answer") if first else None)
    return facts


@dataclass(frozen=True)
class GoalTerminal:
    """一次目标判定的统一停点；公开事件和 Spring 投影复用同一不可变结果。"""

    payload: GoalOutcomePayload
    run_status: str
    stop_field: str | None
    question: str | None
    can_finish: bool
    available_actions: tuple[RecoveryAction, ...]

    def projection(self, conversation_task_id: str, task_version: int) -> GoalProjection:
        """以同一 outcomes 构造权威投影候选，避免成功文案与另一次评价结果漂移。"""
        versions = {(row.goal_revision, row.plan_revision, row.effect_version) for row in self.payload.outcomes}
        if len(versions) != 1:
            raise ValueError("目标结果版本不一致")
        goal_revision, plan_revision, effect_version = next(iter(versions))
        return GoalProjection(
            schemaVersion="2.3",
            conversationTaskId=conversation_task_id,
            taskVersion=task_version,
            goalRevision=goal_revision,
            planRevision=plan_revision,
            effectVersion=effect_version,
            aggregateStatus=self.payload.aggregate_status,
            outcomes=self.payload.outcomes,
            availableActions=self.available_actions,
        )


class GoalRuntime:
    """持有单次运行的目标合同与安全证据；同节点重复登记用稳定引用覆盖而不堆叠。"""

    def __init__(
        self,
        contracts: Sequence[GoalContract],
        run_id: str,
        turn_id: str,
        *,
        evidence_refs: Sequence[Mapping[str, Any]] = (),
        now: Callable[[], datetime] | None = None,
    ) -> None:
        """验证目标集合和运行身份，并恢复此前已持久化的有限证据。"""
        if not contracts or not run_id or not turn_id:
            raise ValueError("目标运行缺少合同或轮次身份")
        self.contracts = tuple(contracts)
        self.run_id, self.turn_id = run_id, turn_id
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._evidence: dict[tuple[str, str], EvidenceRecord] = {}
        for raw in evidence_refs:
            record = self._restore_evidence(raw)
            self._evidence[(record.goal_id, record.node_id)] = record

    @classmethod
    def from_private_state(
        cls,
        goal_state: Mapping[str, Any],
        request: Any,
        plan: DAGPlan,
        *,
        evidence_refs: Sequence[Mapping[str, Any]] = (),
        now: Callable[[], datetime] | None = None,
    ) -> "GoalRuntime":
        """把 TaskStore 的活动合同转换为强类型对象；缺字段时停止执行而不是从模型结果猜测。"""
        fence = request.context["taskAdmission"]["fence"]
        scope_value = fence["scope"]
        scope = GoalScope(str(scope_value["userId"]), str(scope_value["sessionId"]), str(scope_value["conversationEpoch"]), str(fence["conversationTaskId"]))
        descriptions = {item.goal_id: item.description for item in plan.goals}
        contracts: list[GoalContract] = []
        for raw in goal_state.get("goalContracts", []):
            source = raw.get("sourceRef", {})
            constraints = raw.get("constraints")
            if constraints is None:
                # 早期 GR-02 候选只保存引用名；没有值时不能假定限制成立，统一用 ``True`` 等待后端明确核验。
                constraints = {name: True for name in raw.get("constraintRefs", [])}
            contracts.append(
                GoalContract(
                    scope=scope,
                    goal_id=raw["goalId"],
                    goal_revision=goal_state["goalRevision"],
                    plan_revision=goal_state["planRevision"],
                    effect_version=goal_state["effectVersion"],
                    execution_generation=fence["executionGeneration"],
                    intent=raw["intent"],
                    purpose=raw["purpose"],
                    description=raw.get("description") or descriptions[raw["goalId"]],
                    source_ref=SourceRef(source["sourceMessageId"], source["conversationEpoch"], source["start"], source["end"]),
                    object_bindings=raw.get("objectBindings", {}),
                    constraints=constraints,
                    supersedes=tuple(raw.get("supersedes", [])),
                    incomplete_items=tuple(raw.get("incompleteItems", [])),
                    predicate_id=raw["predicateId"],
                    expected_effect=raw["expectedEffect"],
                    node_ids=tuple(raw["nodeIds"]),
                    cancelled=bool(raw.get("cancelled", False)),
                )
            )
        expected = request.context["goalContext"]
        actual_ids = {item.goal_id for item in contracts}
        if (
            goal_state.get("pendingRequestId") is not None
            or (goal_state["goalRevision"], goal_state["planRevision"], goal_state["effectVersion"])
            != (expected["goalRevision"], expected["planRevision"], expected["effectVersion"])
            or actual_ids != set(expected["goalIds"])
        ):
            raise ValueError("活动目标版本或身份与 Spring 许可不一致")
        return cls(contracts, request.run_id, fence["turnId"], evidence_refs=evidence_refs, now=now)

    def _contracts_for(self, node_id: str) -> tuple[GoalContract, ...]:
        """返回节点明确归属的目标；零归属节点不能产生可用于满足目标的证据。"""
        return tuple(contract for contract in self.contracts if node_id in contract.node_ids)

    def recover(
        self,
        node_id: str,
        tool: str,
        arguments: Mapping[str, Any],
        *,
        error_code: str,
        retryable: bool,
        uncertain: bool,
        attempts_used: int = 0,
        elapsed_ms: int = 0,
    ) -> RecoveryDecision:
        """为单个失败节点选择有界恢复动作；不消费预算，也不直接调用工具或原回执接口。"""
        contracts = self._contracts_for(node_id)
        if not contracts:
            raise ValueError("失败节点没有目标归属，不能进入目标恢复")
        settings = load_goal_settings()["goal_recovery"]
        policy = RecoveryPolicy(
            read_retry_limit=settings["read_retry_limit"],
            retry_delay_ms=settings["retry_delay_ms"],
            automatic_deadline_ms=settings["automatic_recovery_deadline_ms"],
        )
        return policy.decide(
            tool=tool,
            goal_ids=tuple(contract.goal_id for contract in contracts),
            argument_digest=argument_fingerprint(arguments),
            error_code=error_code,
            retryable=retryable,
            uncertain=uncertain,
            attempts_used=attempts_used,
            elapsed_ms=elapsed_ms,
        )

    def capture_success(
        self,
        node_id: str,
        tool: str,
        arguments: Mapping[str, Any],
        result: Mapping[str, Any],
        *,
        action_version: int,
    ) -> None:
        """登记已通过工具 Schema 的成功响应；只存受控事实和摘要引用。"""
        captured = self._now()
        for contract in self._contracts_for(node_id):
            record = EvidenceRecord(
                scope=contract.scope,
                goal_id=contract.goal_id,
                node_id=node_id,
                tool_name=tool,
                run_id=self.run_id,
                turn_id=self.turn_id,
                execution_key_hash=digest(f"{self.run_id}:{node_id}:{action_version}"),
                argument_digest=digest(arguments),
                # 结果引用只暴露不可逆摘要；完整 run/node/action 组合仍留在原私有检查点索引中。
                result_ref="checkpoint:" + digest([self.run_id, node_id, action_version]),
                goal_revision=contract.goal_revision,
                execution_generation=contract.execution_generation,
                source_revision=contract.plan_revision,
                result_revision=action_version,
                captured_at=captured,
                facts=_facts(contract, tool, arguments, result),
            )
            self._evidence[(contract.goal_id, node_id)] = record

    def capture_failure(
        self,
        node_id: str,
        tool: str,
        arguments: Mapping[str, Any],
        *,
        error_code: str,
        retryable: bool,
        uncertain: bool,
        action_version: int,
    ) -> None:
        """登记稳定错误类别；未知写与可重试读取采用不同恢复动作。"""
        if uncertain:
            error_class = EvidenceError.UNKNOWN_WRITE
        elif tool in WRITE_TOOLS:
            error_class = EvidenceError.REJECTED_WRITE
        elif retryable or error_code in {"DEPENDENCY_UNAVAILABLE", "RATE_LIMITED"}:
            error_class = EvidenceError.TRANSIENT_READ
        else:
            error_class = EvidenceError.PERMANENT_READ
        captured = self._now()
        for contract in self._contracts_for(node_id):
            record = EvidenceRecord(
                scope=contract.scope,
                goal_id=contract.goal_id,
                node_id=node_id,
                tool_name=tool,
                run_id=self.run_id,
                turn_id=self.turn_id,
                execution_key_hash=digest(f"{self.run_id}:{node_id}:{action_version}"),
                argument_digest=digest(arguments),
                result_ref="error:" + digest([self.run_id, node_id, action_version]),
                goal_revision=contract.goal_revision,
                execution_generation=contract.execution_generation,
                source_revision=contract.plan_revision,
                result_revision=action_version,
                captured_at=captured,
                facts={},
                error_class=error_class,
            )
            self._evidence[(contract.goal_id, node_id)] = record

    def evaluate(self, node_results: Mapping[str, DAGTaskResult]) -> GoalTerminal:
        """先评价每个目标再映射 run 停点；只有 ``all_satisfied`` 允许成功完成。"""
        outcomes = evaluate_goals(self.contracts, tuple(self._evidence.values()), node_results, self._now())
        payload = aggregate_outcomes(outcomes)
        actions = tuple(dict.fromkeys(action for outcome in outcomes for action in outcome.allowed_actions))
        if payload.aggregate_status == AggregateStatus.ALL_SATISFIED:
            return GoalTerminal(payload, "succeeded", None, None, True, actions)
        if payload.aggregate_status == AggregateStatus.WAITING_CONFIRMATION:
            return GoalTerminal(payload, "waiting_confirmation", None, None, False, actions)
        if payload.aggregate_status == AggregateStatus.FAILED:
            return GoalTerminal(payload, "failed", None, None, False, actions)
        if payload.aggregate_status == AggregateStatus.CANCELLED:
            return GoalTerminal(payload, "cancelled", None, None, False, actions)
        question = "部分目标尚未完成，请查看已完成结果，并选择允许的后续操作。"
        return GoalTerminal(payload, "waiting_input", "query", question, False, actions)

    def evidence_refs(self) -> list[dict[str, Any]]:
        """返回可落库的安全证据副本；不包含完整响应、凭证或执行键明文。"""
        rows: list[dict[str, Any]] = []
        for record in sorted(self._evidence.values(), key=lambda item: (item.goal_id, item.node_id)):
            rows.append(
                {
                    "scope": {
                        "userId": record.scope.user_id,
                        "sessionId": record.scope.session_id,
                        "conversationEpoch": record.scope.epoch,
                        "conversationTaskId": record.scope.task_id,
                    },
                    "goalId": record.goal_id,
                    "nodeId": record.node_id,
                    "toolName": record.tool_name,
                    "runId": record.run_id,
                    "turnId": record.turn_id,
                    "executionKeyHash": record.execution_key_hash,
                    "argumentDigest": record.argument_digest,
                    "resultRef": record.result_ref,
                    "goalRevision": record.goal_revision,
                    "executionGeneration": record.execution_generation,
                    "sourceRevision": record.source_revision,
                    "resultRevision": record.result_revision,
                    "capturedAt": record.captured_at.isoformat(),
                    "facts": dict(record.facts),
                    "errorClass": record.error_class.value,
                    "expiresAt": record.expires_at.isoformat() if record.expires_at else None,
                }
            )
        return rows

    @staticmethod
    def _restore_evidence(raw: Mapping[str, Any]) -> EvidenceRecord:
        """严格恢复自身生成的安全证据；结构损坏时显式失败，不能静默丢证后重跑业务。"""
        scope = raw["scope"]
        return EvidenceRecord(
            scope=GoalScope(scope["userId"], scope["sessionId"], scope["conversationEpoch"], scope["conversationTaskId"]),
            goal_id=raw["goalId"],
            node_id=raw["nodeId"],
            tool_name=raw["toolName"],
            run_id=raw["runId"],
            turn_id=raw["turnId"],
            execution_key_hash=raw["executionKeyHash"],
            argument_digest=raw["argumentDigest"],
            result_ref=raw["resultRef"],
            goal_revision=raw["goalRevision"],
            execution_generation=raw["executionGeneration"],
            source_revision=raw["sourceRevision"],
            result_revision=raw["resultRevision"],
            captured_at=datetime.fromisoformat(raw["capturedAt"]),
            facts=raw["facts"],
            error_class=EvidenceError(raw["errorClass"]),
            expires_at=datetime.fromisoformat(raw["expiresAt"]) if raw.get("expiresAt") else None,
        )
