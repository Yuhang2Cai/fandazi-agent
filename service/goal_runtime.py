"""AG04 目标运行协调器：在工具边界登记安全证据，并在停点前统一判定目标。

本模块连接现有 DAG 与纯目标评价器。它不调用模型、业务工具或数据库；外层
``TaskRuntime`` 负责把 ``evidence_refs`` 和公开结果放入原检查点与事务边界。
完整工具响应仍由既有检查点/大结果机制保存，本模块只抽取完成判据所需的有限事实。
"""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import inspect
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
from goals.policy import PREDICATES


WRITE_TOOLS = frozenset(("create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"))

# DAG工具参数使用跨服务驼峰字段，私有合同使用稳定业务字段；只转换已审核字段，未知参数原名保留为限制。
CONTRACT_ARGUMENTS = {
    "cityCode": "city_code",
    "maxPriceCents": "budget_max_cents",
    "storeId": "store_id",
    "dealId": "deal_id",
    "orderId": "order_id",
    "voucherId": "voucher_id",
}
OBJECT_ARGUMENTS = frozenset(("store_id", "deal_id", "order_id", "voucher_id"))
# 报价和确认授权属于一次执行的内部衔接身份，不是用户目标限制；保存到合同会使凭证轮换被误判为目标纠正。
TRANSIENT_WORKFLOW_ARGUMENTS = frozenset(("quoteId", "confirmationGrantId"))


def _requested_store_fields(description: str) -> tuple[str, ...]:
    """从目标描述中只识别协议已登记的门店字段；没有明确字段时至少核验门店名称。"""
    fields: list[str] = []
    for words, field in (("营业时间", "openingHours"), ("地址", "address"), ("电话", "phone"),
            ("人均", "averageSpendCents"), ("是否营业", "open"), ("品类", "category")):
        if words in description:
            fields.append(field)
    return tuple(fields or ("name",))


def build_initial_goal_contracts(goal_state: Mapping[str, Any], request: Any, plan: DAGPlan) -> tuple[GoalContract, ...]:
    """把首次2.3复合计划转换为私有目标合同，并拒绝客户端伪造的启动身份。

    该步骤只读取已经通过 DAG 校验的计划、Spring 任务围栏和可信原文来源。占位目标只解决
    “Spring 创建 task 在先、Agent 规划子目标在后”的顺序问题；返回的合同必须在任何工具
    调用前通过现有目标修订事务提交到双端，不能把占位身份当作业务目标继续执行。
    """
    if goal_state.get("goalContracts") or (goal_state.get("goalRevision"), goal_state.get("planRevision"), goal_state.get("effectVersion")) != (1, 1, 0):
        raise ValueError("首次目标状态不是未初始化版本")
    fence = request.context["taskAdmission"]["fence"]
    expected_context = {"goalRevision": 1, "planRevision": 1, "effectVersion": 0,
        "goalIds": ["bootstrap-" + fence["conversationTaskId"]]}
    if request.context.get("goalContext") != expected_context:
        raise ValueError("启动目标身份与服务端任务不一致")
    source = request.context.get("conversationSource") or {}
    scope_value = fence["scope"]
    if source.get("conversationEpoch") != scope_value.get("conversationEpoch") or not isinstance(source.get("sourceMessageId"), str):
        raise ValueError("启动目标缺少可信原文来源")
    scope = GoalScope(str(scope_value["userId"]), str(scope_value["sessionId"]), str(scope_value["conversationEpoch"]), str(fence["conversationTaskId"]))
    goals = tuple(plan.goals)
    if not goals or len(goals) > 8 or len({item.goal_id for item in goals}) != len(goals):
        raise ValueError("首次计划目标数量或身份无效")
    nodes_by_goal: dict[str, list[Any]] = {item.goal_id: [] for item in goals}
    for task in plan.tasks:
        for goal_id in task.goal_ids:
            if goal_id not in nodes_by_goal:
                raise ValueError("首次计划节点引用未知目标")
            nodes_by_goal[goal_id].append(task)
    contracts: list[GoalContract] = []
    for goal in goals:
        nodes = nodes_by_goal[goal.goal_id]
        predicates = PREDICATES.get((goal.intent, goal.purpose), frozenset())
        if goal.disposition != "planned" or not isinstance(goal.intent, str) or not isinstance(goal.purpose, str) or len(predicates) != 1 or not nodes:
            raise ValueError("首次计划目标缺少可执行语义")
        objects: dict[str, Any] = {}
        constraints: dict[str, Any] = {}
        for node in nodes:
            for name, value in node.arguments.items():
                if name in TRANSIENT_WORKFLOW_ARGUMENTS:
                    continue
                contract_name = CONTRACT_ARGUMENTS.get(name, name)
                if contract_name in OBJECT_ARGUMENTS and isinstance(value, str) and value:
                    objects[contract_name] = value
                    # 对象由 object_bindings 独立核验，不能再复制成限制并要求同一回执重复证明。
                    continue
                if value is not None:
                    constraints[contract_name] = value
        predicate = next(iter(predicates))
        if goal.intent=='group_buy_order' and goal.purpose=='purchase' and any(node.tool=='pay_mock_order' for node in nodes):
            # 已通过授权链/用户支付目的校验的购买支付图，必须同时完成支付才可整体成功。
            # 此标志仅由图结构加严完成条件，不进入工具参数、不赋予额外工具或确认权限。
            constraints['desired_outcome']='order_paid'
        if predicate in {"store_candidates_match", "deal_candidates_match"}:
            constraints.setdefault("query_mode", "find_match")
        if predicate == "requested_store_fields":
            constraints["requested_fields"] = list(_requested_store_fields(goal.description))
        if goal.intent == "store_recommendation" and any(node.tool == "list_deal_packages" for node in nodes):
            constraints["specified_deal_condition"] = True
        contracts.append(GoalContract(
            scope=scope, goal_id=goal.goal_id, goal_revision=2, plan_revision=2, effect_version=0,
            execution_generation=fence["executionGeneration"], intent=goal.intent, purpose=goal.purpose,
            description=goal.description[:240],
            source_ref=SourceRef(source["sourceMessageId"], source["conversationEpoch"], 0, len(request.query)),
            object_bindings=objects, constraints=constraints, supersedes=(), incomplete_items=(predicate,),
            predicate_id=predicate, expected_effect=predicate, node_ids=tuple(node.task_id for node in nodes),
        ))
    return tuple(contracts)


class GoalRevisionUnknown(RuntimeError):
    """表示修订 POST 的提交结果未知；只能回查原 requestId，不能直接重发或换身份。"""


class GoalRevisionCoordinator:
    """按“本地候选 → Spring CAS → 本地激活”的唯一顺序提交目标修订。"""

    def __init__(self, store: Any, authority: Any) -> None:
        """注入私有 TaskStore 与非模型 Spring 管理客户端。"""
        self.store = store
        self.authority = authority

    async def apply(
        self,
        request: Any,
        fence: Mapping[str, Any],
        owner: str,
        request_id: str,
        expected: Mapping[str, int],
        candidate: Mapping[str, Any],
        state: dict[str, Any],
        *,
        invalidated_node_ids: Sequence[str] = (),
    ) -> Mapping[str, Any]:
        """提交并激活一个候选；任一 CAS 失败都保持调用前检查点不变。

        HTTP 在两个本地短事务之间执行。仅网络未知会查询同一 ``requestId``；明确冲突
        直接上抛。活动计划和证据必须在本地候选成功激活后才替换。
        """
        pending = await self._call(self.store.stage_goal_revision, fence, owner, request_id, dict(expected), dict(candidate))
        try:
            receipt = await self.authority.commit_goal_revision(request, fence, pending, dict(expected), dict(candidate))
        except GoalRevisionUnknown:
            receipt = await self.authority.read_goal_revision(
                request.user_id,
                request.session_id,
                fence["conversationTaskId"],
                request_id,
            )
        await self._call(self.store.activate_goal_revision, fence, owner, receipt)

        # 只有本地 CAS 激活成功后才修改内存检查点；异常路径没有半张新图或证据丢失。
        invalidated = set(invalidated_node_ids)
        state["plan"] = copy.deepcopy(candidate["plan"])
        state["completedTasks"] = {
            key: value for key, value in state.get("completedTasks", {}).items() if key not in invalidated
        }
        state["goalEvidenceRefs"] = [
            row for row in state.get("goalEvidenceRefs", []) if row.get("nodeId") not in invalidated
        ]
        projection = candidate["projection"]
        # 新计划与同版本公开结果在同一内存检查点中落下；TaskRuntime随后一次保存，
        # 避免进程在ACK后留下“新图+旧目标结果”的可恢复半状态。
        state["goalOutcomes"] = {
            "aggregateStatus": projection["aggregateStatus"],
            "outcomes": copy.deepcopy(projection["outcomes"]),
        }
        state["goalRevisionRequestId"] = request_id
        return receipt

    @staticmethod
    async def _call(method: Callable[..., Any], *args: Any) -> Any:
        """兼容生产同步数据库方法与异步测试替身，避免在模块内持锁等待网络。"""
        # 生产 TaskStore 使用同步 SQLAlchemy；先在线程内完成短事务，不能在事件循环直接调用。
        # 异步测试替身则保持原协程语义，便于断言本地候选、远端提交和本地激活的严格顺序。
        if inspect.iscoroutinefunction(method):
            return await method(*args)
        value = await asyncio.to_thread(method, *args)
        # 某些适配器用普通可调用对象返回协程；识别返回值，避免把未等待协程误当事务回执。
        if inspect.isawaitable(value):
            return await value
        return value


def _identifier(row: Mapping[str, Any], kind: str) -> str | None:
    """按当前资源类型读取公开ID；关联门店/套餐不能代替订单，缺失时不猜测内部主键。"""
    # 列表资源使用publicId，订单协议专用orderId；同一回执可能含多个关联对象，不能按全局字段顺序选择。
    fields={'order':('orderId',),'store':('publicId','storeId'),'deal':('publicId','dealId'),
            'voucher':('publicId','voucherId'),'coupon':('publicId','couponId'),
            'refund':('publicId',),'complaint':('publicId',)}
    for field in fields.get(kind,()):
        value = row.get(field)
        if isinstance(value, str) and value:
            return value
    return None


def _resource(kind: str, row: Mapping[str, Any]) -> dict[str, Any] | None:
    """从已校验工具结果构造评价器允许的有限资源摘要，主动排除凭证和完整正文。"""
    resource_id = _identifier(row, kind)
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
    # 请求参数与已通过工具输出 Schema 的结果都可证明同一稳定限制；只保留与合同完全相等的白名单字段。
    verified={**_verified_constraints(contract,arguments),**_verified_constraints(contract,result)}
    facts: dict[str, Any] = {"verified_constraints": verified}
    # 对象既可来自工具参数，也可来自权威结果。结果只补请求未携带的对象，合同仍逐项比较具体身份。
    object_aliases = {"store_id": "storeId", "deal_id": "dealId", "order_id": "orderId", "voucher_id": "voucherId"}
    objects: dict[str, Any] = {}
    for key, field in object_aliases.items():
        value = arguments.get(field) if arguments.get(field) is not None else result.get(field)
        if isinstance(value, str) and value:
            objects[key] = value
    facts["objects"] = objects

    if tool in {"search_stores", "list_deal_packages"}:
        field, kind = ("stores", "store") if tool == "search_stores" else ("deals", "deal")
        rows = result.get(field)
        safe_rows = rows if isinstance(rows, list) else []
        facts.update(query_completed=isinstance(rows, list), candidate_ids=[value for row in safe_rows if isinstance(row, Mapping) if (value := _identifier(row, kind))])
        if safe_rows and isinstance(safe_rows[0], Mapping):
            facts["resource"] = _resource(kind, safe_rows[0])
    elif tool == "get_store_detail":
        row = result.get("store") if isinstance(result.get("store"), Mapping) else result
        identifier = _identifier(row, "store")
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
            identifier = _identifier(rows[0], kind)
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
        from service.knowledge_answer import knowledge_fragments
        rows = result.get("faqs")
        fragments = knowledge_fragments(result)
        # 目标事实保留所有完整来源；最终版本和撤回状态仍由Spring交付许可核验。
        facts.update(query_completed=isinstance(rows, list), grounded=bool(fragments),
                     answer="\n".join(fragments) if fragments else None)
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

    def synchronize_effect_version(self, authoritative: int) -> None:
        """把合同切到Spring刚提交的效果版本；只允许同版本或严格递增一版。"""
        versions={contract.effect_version for contract in self.contracts}
        if len(versions)!=1:raise ValueError('目标合同效果版本不一致')
        current=next(iter(versions))
        if authoritative==current:return
        if type(authoritative) is not int or authoritative!=current+1:
            raise ValueError('目标合同效果版本不连续')
        # 合同的对象、限制、来源和完成条件保持不变；新证据与本轮公开结果从此使用已提交版本。
        self.contracts=tuple(replace(contract,effect_version=authoritative) for contract in self.contracts)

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

    def evidence_records(self) -> tuple[EvidenceRecord, ...]:
        """返回当前安全证据的不可变快照，供剩余计划计算提交锚点与失效闭包。

        调用方只能读取固定 ``EvidenceRecord``；完整工具响应和确认凭证从未进入该集合。
        """
        return tuple(sorted(self._evidence.values(), key=lambda item: (item.goal_id, item.node_id)))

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
