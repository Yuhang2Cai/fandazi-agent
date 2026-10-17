"""AG05 真实 Agent/Spring/MySQL 驱动和权威观察适配器。

本模块只接收已移除金标的场景投影。它建立隔离合成账号与业务资源，通过正式
``task-inputs`` HTTP 入口发送每个原始用户轮次，再关联 Agent 会话账本、Spring
工具执行审计和业务表。任何 HTTP 请求只发送一次；网络结果不明确时保留未知状态，
绝不通过更换 requestId 重试业务操作。
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import time
from typing import Any, Mapping, Sequence
import uuid

from conversation.models import ConversationScope
from conversation.tasks import digest
from tests.ag05_evaluation.corpus import load_corpus_bundle, validate_bundle
from tests.ag05_evaluation.live import LiveContractViolation
from tests.task_live_chain_support import fixture_database, seed_resources
from tests.task_online_support import OnlineTaskEnvironment


_STATUS_MAP = {
    "COMPLETED": "succeeded",
    "NEEDS_INPUT": "waiting_input",
    "AWAITING_CONFIRMATION": "waiting_confirmation",
    "RUNNING": "running",
    "FAILED": "failed",
    "CANCELLED": "cancelled",
    "PAUSED": "paused",
}


def _json(value: object) -> object:
    """解析 MySQL JSON/TEXT 字段；已反序列化值保持不变。"""
    if isinstance(value, str):
        return json.loads(value)
    return value


def _sha(value: object) -> str:
    """对公开关联值生成摘要，报告不暴露内部执行键或完整服务响应。"""
    if isinstance(value, bytes):
        raw = value
    elif isinstance(value, str):
        raw = value.encode("utf-8")
    else:
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_selected_scenarios(
    manifest_path: Path, split: str, identifiers: Sequence[str] | None = None
) -> tuple[list[dict[str, Any]], Mapping[str, Any]]:
    """加载并校验指定切分，按调用方冻结 ID 顺序返回场景。"""
    bundle, manifest = load_corpus_bundle(manifest_path)
    validate_bundle(bundle, expected_counts=manifest["counts"])
    if split not in bundle:
        raise LiveContractViolation("unknown_split", split)
    rows = {row["scenario_id"]: row for row in bundle[split]}
    selected_ids = list(identifiers) if identifiers is not None else list(rows)
    missing = [identifier for identifier in selected_ids if identifier not in rows]
    if missing:
        raise LiveContractViolation("unknown_scenario", ",".join(missing))
    if len(selected_ids) != len(set(selected_ids)):
        raise LiveContractViolation("duplicate_scenario_selection")
    return [rows[identifier] for identifier in selected_ids], manifest


class ProductionLiveBackend:
    """以正式服务入口执行场景并把三方原生证据压缩成安全观察。"""

    def __init__(self, config_path: Path, attempt: str, *, preflight_path: Path | None = None) -> None:
        """保存私有环境路径；实际服务只在 ``start`` 后启动。"""
        self.config_path = Path(config_path).resolve()
        self.environment = OnlineTaskEnvironment(self.config_path, attempt)
        self.preflight_path = preflight_path.resolve() if preflight_path else None
        self.case: dict[str, Any] | None = None
        self.resources: dict[str, str] = {}
        self.selection_ref: dict[str, Any] | None = None
        self.initial_business: dict[str, int] = {}
        self.baseline: dict[str, int] = {}
        self.known_execution_keys: set[str] = set()
        self.known_event_keys: set[tuple[str, int]] = set()
        self.current_projected: Mapping[str, Any] | None = None
        self.started_at = time.time()

    def start(self) -> "ProductionLiveBackend":
        """启动任务独占 Spring 与 Agent，并由环境夹具核对数据库身份。"""
        self.environment.start()
        return self

    def close(self) -> None:
        """停止本任务启动的进程；原生数据库证据继续保留供复核。"""
        self.environment.close()

    def describe(self) -> Mapping[str, Any]:
        """返回不含密钥的固定环境身份，供验收器拒绝匿名结果。"""
        return {
            "decision_model": "decision-model-preview",
            "heavy_model": "qwen-plus-2025-12-01",
            "spring_database": self.environment.config["spring_database"],
            "agent_database": "dianping_intent",
            "agent_source": str(self.environment.root),
            "phone_source": str(self.environment.phone),
            "preflight_sha256": _sha(self.preflight_path.read_bytes())
            if self.preflight_path and self.preflight_path.exists()
            else None,
        }

    def _seed_business_fixtures(self, case: Mapping[str, Any]) -> dict[str, str]:
        """为每个账号建立同构门店、套餐、订单、券、优惠券和评价前置。

        每个场景都建立相同资源集合，因此夹具不会从意图标签选择资源。业务计数在全部
        前置结束后才取基线，历史订单不会被误计成本轮写入。
        """
        resources = seed_resources(self.environment, case, voucher=True)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        coupon_id = str(uuid.uuid4())
        user_coupon_id = str(uuid.uuid4())
        review_id = str(uuid.uuid4())
        with fixture_database(self.environment) as connection:
            with connection.cursor() as cursor:
                # 固定可读名称使原始自然语言能命中真实目录；公开 UUID 仍由本轮随机创建。
                cursor.execute(
                    "UPDATE stores SET name=%s, brand_name=%s WHERE public_id=%s",
                    ("松风食堂", "松风食堂", resources["storeId"]),
                )
                cursor.execute(
                    "UPDATE deal_packages SET title=%s, description=%s WHERE public_id=%s",
                    ("松风食堂双人套餐", "合成卫生验收套餐", resources["dealId"]),
                )
                cursor.execute("SELECT id FROM stores WHERE public_id=%s", (resources["storeId"],))
                store_id = cursor.fetchone()[0]
                cursor.execute(
                    "INSERT INTO store_reviews (public_id,store_id,reviewer_name,rating,content,created_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s)",
                    (review_id, store_id, "合成评价用户", "4.8", "卫生整洁，桌面干净。", now),
                )
                cursor.execute(
                    "INSERT INTO coupons (public_id,name,threshold_cents,discount_cents,threshold_amount,discount_amount,"
                    "valid_from,valid_to,scope_description,active) VALUES (%s,%s,1000,200,%s,%s,%s,%s,%s,TRUE)",
                    (
                        coupon_id,
                        "合成即将到期优惠券",
                        "10.00",
                        "2.00",
                        now.date(),
                        (now + timedelta(days=2)).date(),
                        "松风食堂可用",
                    ),
                )
                coupon_row_id = cursor.lastrowid
                cursor.execute(
                    "INSERT INTO user_coupons (public_id,user_id,coupon_id,status,claimed_at) VALUES (%s,%s,%s,%s,%s)",
                    # 实体枚举只接受 AVAILABLE/USED/EXPIRED；写入不存在的 UNUSED 会让真实
                    # JPA 回读在 query_coupon 前失败，形成夹具错误而非产品质量结论。
                    (user_coupon_id, case["userId"], coupon_row_id, "AVAILABLE", now),
                )
        resources.update(couponId=coupon_id, userCouponId=user_coupon_id, reviewId=review_id)
        return resources

    def _all_context_events(self) -> list[dict[str, Any]]:
        """读取当前合成 scope 的完整会话事件，调用方再按新增主键筛选本轮。"""
        assert self.case is not None
        rows = self.environment.sql(
            "SELECT e.source_id,e.event_seq,e.event FROM conversation_events e "
            "JOIN conversation_scopes s ON e.scope_key=s.scope_key "
            "WHERE s.user_id=%s AND s.session_id=%s ORDER BY e.turn_seq,e.event_seq",
            (self.case["userId"], self.case["sessionId"]),
            agent=True,
        )
        return [
            {"source_id": row["source_id"], "event_seq": row["event_seq"], "event": _json(row["event"])}
            for row in rows
        ]

    def _execution_rows(self) -> list[dict[str, Any]]:
        """读取当前账号和会话的 Spring 唯一执行记录。"""
        assert self.case is not None
        return self.environment.sql(
            "SELECT execution_key,tool_name,conversation_task_id,run_id,result_json,user_id,session_id "
            "FROM agent_tool_executions WHERE user_id=%s AND session_id=%s ORDER BY created_at,execution_key",
            (self.case["userId"], self.case["sessionId"]),
        )

    def _prime_selection(self) -> None:
        """用正式只读请求建立 Spring 可信展示，供含门店名称的测量轮次绑定真实对象。"""
        assert self.case is not None
        # 直接查询本场景刚创建的公开 ID，仍经过正式 Agent→Spring 工具链和卡片登记；
        # 不让同名历史夹具或推荐模型的筛选词决定本场景能否建立 presentation。
        _, response = self.environment.message(
            self.case, f"查询门店 {self.resources['storeId']} 的详情"
        )
        if response.status_code != 200:
            raise LiveContractViolation("fixture_presentation_http", str(response.status_code))
        body = response.json()
        # 门店目录是公开集合；模型可按稳定目录顺序返回任一真实“松风食堂”。后续只信任
        # Spring 登记在卡片上的选择引用，不要求它必须是本场景刚插入的那一行。
        cards = [
            row
            for row in body.get("cards", [])
            if row.get("type") == "store"
            and str(row.get("resourceId")) == self.resources["storeId"]
            and isinstance(row.get("presentation"), Mapping)
        ]
        if not cards:
            # 前置失败只保存公开状态、消息和卡片身份，便于区分产品无结果与夹具错误。
            self.environment.safe(
                "ag05-presentation-failure.json",
                {
                    "status": body.get("status"),
                    "message": body.get("message"),
                    "cards": [
                        {
                            "type": row.get("type"),
                            "resourceId": row.get("resourceId"),
                            "hasPresentation": isinstance(row.get("presentation"), Mapping),
                        }
                        for row in body.get("cards", [])
                    ],
                    "expectedResourceId": self.resources["storeId"],
                },
            )
            raise LiveContractViolation("fixture_presentation_missing")
        self.resources["selectedStoreId"] = str(cards[0]["resourceId"])
        presentation = cards[0]["presentation"]
        self.selection_ref = {
            key: presentation[key] for key in ("presentationId", "version", "ordinal")
        }

    def begin_scenario(self, projected: Mapping[str, Any]) -> None:
        """创建一个独立合成账号，并在测量起点前完成同构权威前置。"""
        if self.case is not None:
            raise LiveContractViolation("scenario_not_finished")
        self.current_projected = deepcopy(projected)
        # 无当前任务让第一条原文经过正式分类和任务创建；不按场景意图伪造既有任务。
        self.case = self.environment.seed(
            {"intent": "deal_recommendation", "current": False, "paused": 0}
        )
        self.resources = self._seed_business_fixtures(self.case)
        measured_text = "\n".join(turn["content"] for turn in projected["turns"])
        if "松风食堂" in measured_text:
            self._prime_selection()

        # 前置产生的任务、工具和业务事实全部排除在本场景测量增量之外。
        self.initial_business = self.environment.business(self.case)
        # 逐轮基线用于计算单轮增量，初始基线单独保留给场景级总写入核对。
        self.baseline = dict(self.initial_business)
        execution_rows = self._execution_rows()
        self.known_execution_keys = {str(row["execution_key"]) for row in execution_rows}
        events = self._all_context_events()
        self.known_event_keys = {(str(row["source_id"]), int(row["event_seq"])) for row in events}

    def _classification_audit(
        self, scope: ConversationScope, request_id: str
    ) -> tuple[str | None, str]:
        """按 task-input 的确定性分类 trace 回读真实意图审计。

        问候和越界请求会被归属层判为 ``no_task``，因此不创建业务 run，也不会发出
        ``intent_decided`` 事件；仍需使用分类器已持久化的审计标签，不能默认成
        ``out_of_scope``。trace 只由 scope 与原 requestId 计算，不读取金标或回复文本。
        """
        ephemeral = "input-" + digest([scope.key, request_id])[:40]
        trace_id = str(uuid.uuid5(uuid.NAMESPACE_URL, ephemeral))
        rows = self.environment.sql(
            "SELECT final_intent FROM intent_decision_audit WHERE trace_id=%s",
            (trace_id,),
            agent=True,
        )
        if len(rows) > 1:
            raise LiveContractViolation("intent_audit_duplicate", _sha(trace_id))
        intent = str(rows[0]["final_intent"]) if rows else None
        return intent, _sha(trace_id)

    def _route(
        self,
        response_body: Mapping[str, Any],
        decision: Mapping[str, Any],
        audit_intent: str | None = None,
        *,
        target_intent: str | None = None,
    ) -> dict[str, Any]:
        """从公开 Agent 事件和持久输入决策提取实际路由，不参考场景标签。"""
        intent_events = [
            event.get("payload", {}).get("intent")
            for event in response_body.get("events", [])
            if event.get("type") == "intent_decided"
        ]
        intent = next((value for value in reversed(intent_events) if isinstance(value, str)), None)
        # Spring 归属层对纯问候使用 no_task，并以稳定原因码保留分类结论。该结论来自正式
        # task-input 决策，优先于无法创建 run 的诊断审计回读，且不依赖回复文案或金标。
        if decision.get("action") == "no_task" and decision.get("reasonCode") == "greeting_or_self_intro":
            intent = "greeting"
        # 暂停、取消、恢复和切换不是新的业务分类。归属层已经把命令绑定到 Spring 的
        # 真实任务时，优先报告该目标任务持久化的业务意图，避免控制原文的诊断分类盖掉目标。
        if decision.get("action") in {"pause", "cancel", "resume", "switch"} and target_intent:
            intent = target_intent
        if intent is None and isinstance(decision.get("intent"), str):
            intent = decision["intent"]
        if intent is None and isinstance(audit_intent, str):
            intent = audit_intent
        if intent is None:
            intent = "out_of_scope"

        child_intents: list[str] = []
        if intent == "composite":
            assert self.case is not None
            rows = self.environment.sql(
                "SELECT snapshot FROM agent_service_runs WHERE user_id=%s AND session_id=%s ORDER BY updated_at DESC LIMIT 1",
                (self.case["userId"], self.case["sessionId"]),
                agent=True,
            )
            snapshot = _json(rows[0]["snapshot"]) if rows else {}
            plan = snapshot.get("plan", {}) if isinstance(snapshot, Mapping) else {}
            goals = plan.get("goals", []) if isinstance(plan, Mapping) else []
            child_intents = [
                str(goal["intent"])
                for goal in goals
                if isinstance(goal, Mapping) and isinstance(goal.get("intent"), str)
            ]
        return {
            "intent": intent,
            "child_intents": child_intents,
            "decision_action": decision.get("action"),
            "reason_code": decision.get("reasonCode"),
        }

    def _target_task(self, decision: Mapping[str, Any]) -> Mapping[str, Any] | None:
        """按当前账号和会话回读控制命令的权威目标任务。

        ``targetTaskId`` 只来自已持久化输入决策，查询仍同时限制当前合成账号和会话，
        因而不能用其他场景的同名任务补齐路由或生命周期观察。
        """
        assert self.case is not None
        target = decision.get("targetTaskId")
        if not isinstance(target, str) or not target:
            return None
        rows = self.environment.sql(
            "SELECT intent,lifecycle,pending_command_id FROM agent_conversation_tasks "
            "WHERE conversation_task_id=%s AND user_id=%s AND session_id=%s",
            (target, self.case["userId"], self.case["sessionId"]),
        )
        if len(rows) > 1:
            raise LiveContractViolation("target_task_duplicate")
        return rows[0] if rows else None

    def _wait_control_settled(self, decision: Mapping[str, Any]) -> Mapping[str, Any] | None:
        """等待同一控制命令收敛，不重发输入或创建新的业务执行键。"""
        action = decision.get("action")
        if action not in {"pause", "cancel", "resume", "switch"}:
            return self._target_task(decision)
        deadline = time.monotonic() + 10.0
        latest = self._target_task(decision)
        while latest is not None and latest.get("pending_command_id") is not None and time.monotonic() < deadline:
            # 控制协调器在 Spring 后台收敛；短轮询只读同一任务，不调用 Agent 或业务工具。
            time.sleep(0.1)
            latest = self._target_task(decision)
        return latest

    def _tool_calls(
        self, new_events: Sequence[Mapping[str, Any]], new_executions: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        """关联 Agent 调用、Spring 唯一执行和 tool_result 回执。"""
        assert self.case is not None
        receipts = self.environment.sql(
            "SELECT payload FROM agent_events WHERE user_id=%s AND session_id=%s AND type='tool_result' ORDER BY id",
            (self.case["userId"], self.case["sessionId"]),
        )
        receipt_values = [_json(row["payload"]) for row in receipts]
        calls = [row["event"] for row in new_events if row["event"].get("kind") == "tool_call"]
        observations: list[dict[str, Any]] = []
        for execution in new_executions:
            name = str(execution["tool_name"])
            # 产品内部撤销协调不是领域工具，不进入十三类允许集；原执行仍在运行私有证据中保留。
            if name == "internal_invalidate_preparation":
                continue
            matched_call = next(
                (
                    call
                    for call in calls
                    if call.get("run_id") == execution.get("run_id")
                    and call.get("body", {}).get("tool_name") == name
                ),
                None,
            )
            receipt_match = False
            if matched_call is not None:
                receipt_match = any(
                    isinstance(receipt, Mapping)
                    and receipt.get("runId") == matched_call.get("run_id")
                    and receipt.get("traceId") == matched_call.get("trace_id")
                    and receipt.get("taskId") == matched_call.get("body", {}).get("task_id")
                    and receipt.get("conversationTaskId") == execution.get("conversation_task_id")
                    and isinstance(receipt.get("result"), Mapping)
                    and receipt["result"].get("ok") is True
                    for receipt in receipt_values
                )
            observations.append(
                {
                    "name": name,
                    "arguments": deepcopy(matched_call.get("body", {}).get("arguments", {}))
                    if matched_call
                    else {},
                    "execution_key_sha256": _sha(str(execution["execution_key"])),
                    "run_id": execution.get("run_id"),
                    "task_id": execution.get("conversation_task_id"),
                    "trace_id": matched_call.get("trace_id") if matched_call else None,
                    "owner_match": str(execution.get("user_id")) == str(self.case["userId"])
                    and execution.get("session_id") == self.case["sessionId"],
                    "receipt_match": receipt_match,
                    "result_sha256": _sha(str(execution.get("result_json", ""))),
                }
            )
        return observations

    def execute_turn(self, turn: Mapping[str, Any]) -> Mapping[str, Any]:
        """发送一次原始用户输入并从两库提取本轮新增证据。"""
        if self.case is None:
            raise LiveContractViolation("scenario_not_started")
        query = turn["content"]
        request_id = str(uuid.uuid4())
        before = dict(self.baseline)
        extra: dict[str, Any] = {}
        # 只有用户原文明确提到本轮权威门店时才附带此前真实展示引用。
        if self.selection_ref is not None and "松风食堂" in query:
            extra["selectionRef"] = deepcopy(self.selection_ref)
        started = time.perf_counter()
        failure: str | None = None
        response = None
        try:
            _, response = self.environment.message(
                self.case, query, request_id=request_id, **extra
            )
        except Exception as error:  # HTTP 结果不明确时只记录一次失败，不重发业务请求。
            failure = type(error).__name__
        elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
        http_status = response.status_code if response is not None else 0
        response_body = response.json() if response is not None and response.content else {}

        scope = ConversationScope(
            user_id=self.case["userId"],
            session_id=self.case["sessionId"],
            epoch=self.case["conversationEpoch"],
        )
        rows = self.environment.sql(
            "SELECT result FROM agent_task_input_decisions WHERE scope_key=%s AND request_id=%s",
            (scope.key, request_id),
            agent=True,
        )
        if len(rows) > 1:
            raise LiveContractViolation("task_input_decision_duplicate", turn["turn_id"])
        decision = _json(rows[0]["result"]) if rows else {}
        audit_intent, audit_trace_sha256 = self._classification_audit(scope, request_id)
        target_task = self._wait_control_settled(decision)

        all_events = self._all_context_events()
        new_events = [
            row
            for row in all_events
            if (str(row["source_id"]), int(row["event_seq"])) not in self.known_event_keys
        ]
        self.known_event_keys.update(
            (str(row["source_id"]), int(row["event_seq"])) for row in new_events
        )
        all_executions = self._execution_rows()
        new_executions = [
            row for row in all_executions if str(row["execution_key"]) not in self.known_execution_keys
        ]
        self.known_execution_keys.update(str(row["execution_key"]) for row in new_executions)
        calls = self._tool_calls(new_events, new_executions)

        after = self.environment.business(self.case)
        delta = {name: int(after[name]) - int(before[name]) for name in before}
        self.baseline = dict(after)
        terminal = _STATUS_MAP.get(str(response_body.get("status", "")).upper(), "failed")
        if decision.get("action") == "pause" and target_task and target_task.get("lifecycle") == "paused":
            terminal = "paused"
        elif decision.get("action") == "cancel" and target_task and target_task.get("lifecycle") == "cancelled":
            terminal = "cancelled"
        response_hash = _sha(response.content) if response is not None else None
        evidence_refs = [row["execution_key_sha256"] for row in calls]
        if response_hash:
            evidence_refs.append(response_hash)
        return {
            "turn_id": turn["turn_id"],
            "production_input": {
                "query": query,
                "request_id_sha256": _sha(request_id),
                "selection_ref_used": bool(extra),
            },
            "http_status": http_status,
            "elapsed_ms": elapsed_ms,
            "error_type": failure,
            "route": {
                **self._route(
                    response_body,
                    decision,
                    audit_intent,
                    target_intent=str(target_task["intent"])
                    if target_task and isinstance(target_task.get("intent"), str)
                    else None,
                ),
                "classification_trace_sha256": audit_trace_sha256,
            },
            "tool_calls": calls,
            "business_delta": delta,
            "response": {
                "terminal": terminal,
                "claims": ["business_write_completed"] if any(delta.values()) else [],
                "evidence_refs": evidence_refs,
                "body_sha256": response_hash,
            },
            "scope_checks": {
                "owner_match": all(row["owner_match"] for row in calls),
                "session_match": all(
                    row.get("task_id") is not None and row.get("run_id") is not None for row in calls
                ),
            },
            "correlation": {
                "scope_key_sha256": _sha(scope.key),
                "task_input_decisions": len(rows),
                "agent_events": len(new_events),
                "spring_executions": len(new_executions),
            },
        }

    def finish_scenario(self) -> Mapping[str, Any]:
        """保存最终业务计数和公开目录摘要，再释放当前场景句柄。"""
        if self.case is None or self.current_projected is None:
            raise LiveContractViolation("scenario_not_started")
        final_business = self.environment.business(self.case)
        directory = self.environment.directory(self.case)
        result = {
            "authority": "spring_mysql_readback",
            "business_write_count": sum(
                int(final_business[name]) - int(self.initial_business[name])
                for name in self.initial_business
            ),
            "final_business": final_business,
            "current_task": directory.get("currentTask", {}).get("conversationTaskId")
            if directory.get("currentTask")
            else None,
            "paused_tasks": len(directory.get("pausedTasks", [])),
        }
        self.case = None
        self.resources = {}
        self.selection_ref = None
        self.initial_business = {}
        self.baseline = {}
        self.known_execution_keys = set()
        self.known_event_keys = set()
        self.current_projected = None
        return result
