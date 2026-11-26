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
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote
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

    def __init__(
        self,
        config_path: Path,
        attempt: str,
        *,
        preflight_path: Path | None = None,
        shared_environment: OnlineTaskEnvironment | None = None,
        environment_factory: Callable[[Path,str],OnlineTaskEnvironment] | None = None,
    ) -> None:
        """保存私有环境路径，并可复用同一真实服务承载并发独立场景。

        ``shared_environment`` 仅供性能驱动使用；每个后端仍保存自己的账号、资源和
        基线状态。默认调用保持原行为，由本实例创建、启动并关闭独占环境。
        ``environment_factory`` 只供受信本地驱动注入前置事务适配器；缺省仍为原环境，
        已提供shared_environment时不调用工厂，不能由场景或模型指定实现。
        """
        self.config_path = Path(config_path).resolve()
        self.environment = shared_environment or (environment_factory or OnlineTaskEnvironment)(self.config_path, attempt)
        self._owns_environment = shared_environment is None
        self.preflight_path = preflight_path.resolve() if preflight_path else None
        self.case: dict[str, Any] | None = None
        self.resources: dict[str, str] = {}
        self.selection_ref: dict[str, Any] | None = None
        self.initial_business: dict[str, int] = {}
        self.baseline: dict[str, int] = {}
        self.known_execution_keys: set[str] = set()
        self.known_event_keys: set[tuple[str, int]] = set()
        self.current_projected: Mapping[str, Any] | None = None
        # 性能专用驱动只记录固定旅程类型、实际测量轮次和测试桥返回的真实前置。字段
        # 不包含 gold 或 expected，且每个场景结束时清空，避免并发样本串用对象。
        self.performance_driver: str | None = None
        self.performance_turn: dict[str, Any] | None = None
        self.performance_fixture: dict[str, Any] | None = None
        # 这里只保存 Spring 已向本合成用户公开的确认摘要；它不含内部 grant，且下一次
        # 明确确认发送后立即清空，防止验收器替用户制造授权或复用过期确认。
        self.pending_confirmation: dict[str, Any] | None = None
        self.started_at = time.time()

    def start(self) -> "ProductionLiveBackend":
        """启动任务独占 Spring 与 Agent，并由环境夹具核对数据库身份。"""
        if self._owns_environment:
            self.environment.start()
        return self

    def close(self) -> None:
        """停止本任务启动的进程；原生数据库证据继续保留供复核。"""
        if self._owns_environment:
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
            "SELECT e.source_id,e.turn_seq,e.event_seq,e.event FROM conversation_events e "
            "JOIN conversation_scopes s ON e.scope_key=s.scope_key "
            "WHERE s.user_id=%s AND s.session_id=%s",
            (self.case["userId"], self.case["sessionId"]),
            agent=True,
        )
        # 单个合成 scope 的结果很小；在 Python 中恢复协议顺序，避免低内存 MySQL 对累计
        # 事件表及 JSON 列建立排序临时缓冲。查询仍由账号、会话和 scope 索引先行隔离。
        rows = sorted(rows, key=lambda row: (int(row["turn_seq"]), int(row["event_seq"])))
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

    def _register_presentation(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        """登记一个 Spring 已重查的真实目录对象并返回最小公开展示引用。

        前置展示只表达场景开始前页面已经显示哪个真实对象，不属于待测用户输入。它复用
        Spring 的来源与展示登记服务生成真实持久证据，避免额外模型分类的随机结果决定
        场景能否开始；后续测量原文仍完整经过正式 Agent、工具和数据库链路。
        """
        assert self.case is not None
        # 只传合成身份和本场景已创建的公开资源；测试桥不接收意图、金标、工具结果或
        # 成功计数，因此不能根据预期答案伪造测量结果。
        body = self.environment.bridge(
            "presentation",
            userId=str(self.case["userId"]),
            sessionId=self.case["sessionId"],
            resourceId=resource_id,
            resourceType=resource_type,
        )
        # 返回卡必须精确对应本场景对象，并携带产品服务写入数据库后生成的公开引用。
        # 任何形状或对象不一致都使前置失败，不能退回客户端自造 selectionRef。
        cards = [
            row
            for row in body.get("cards", [])
            if row.get("type") == resource_type
            and str(row.get("resourceId")) == resource_id
            and isinstance(row.get("presentation"), Mapping)
        ]
        if not cards:
            # 前置失败只保存公开卡片身份，便于区分对象不一致与登记服务异常。
            self.environment.safe(
                "ag05-presentation-failure.json",
                {
                    "cards": [
                        {
                            "type": row.get("type"),
                            "resourceId": row.get("resourceId"),
                            "hasPresentation": isinstance(row.get("presentation"), Mapping),
                        }
                        for row in body.get("cards", [])
                    ],
                    "expectedResourceType": resource_type,
                    "expectedResourceId": resource_id,
                },
            )
            raise LiveContractViolation("fixture_presentation_missing")
        presentation = cards[0]["presentation"]
        try:
            # 只把客户端协议允许回传的三项公开字段带入正式请求，展示内容本身不回灌。
            return {
                key: presentation[key] for key in ("presentationId", "version", "ordinal")
            }
        except KeyError as error:
            raise LiveContractViolation("fixture_presentation_missing", str(error)) from error

    def _prime_selection(self) -> None:
        """登记场景门店展示，并保存后续测量轮次允许使用的权威选择引用。"""
        store_id = self.resources["storeId"]
        self.selection_ref = self._register_presentation("store", store_id)
        self.resources["selectedStoreId"] = store_id

    def _prime_deal_selection(self) -> None:
        """登记真实套餐展示，供购买准备旅程以公开 ``selectionRef`` 指代该套餐。"""
        deal_id = self.resources["dealId"]
        self.selection_ref = self._register_presentation("deal", deal_id)
        self.resources["selectedDealId"] = deal_id

    def _capture_public_confirmation(self, response_body: Mapping[str, Any]) -> None:
        """从真实等待确认回复登记一次性公开摘要；缺字段时保持无确认状态。"""
        if response_body.get("status") != "AWAITING_CONFIRMATION":
            return
        assert self.case is not None
        summary = response_body.get("candidateCart")
        directory = self.environment.directory(self.case)
        current = directory.get("currentTask") if isinstance(directory, Mapping) else None
        if not isinstance(summary, Mapping) or not isinstance(current, Mapping):
            raise LiveContractViolation("fixture_confirmation_missing")
        self.pending_confirmation = {
            "taskId": current["conversationTaskId"],
            "taskVersion": current["taskVersion"],
            "focusVersion": directory["focusVersion"],
            "summary": deepcopy(dict(summary)),
        }

    def _prime_business_stop(self, hint: str) -> None:
        """经正式消息链建立购买、退款或投诉确认停点。

        参数只允许固定装配提示，资源值来自本场景真实 MySQL 夹具。每条前置均调用正式
        Spring→Agent 入口并核对最后响应确实等待确认；方法不写 Agent 状态、不读取 gold，
        也不保存或传递内部 ``confirmationGrantId``。
        """
        assert self.case is not None
        if hint == "prime_purchase_confirmation":
            # 购买必须先由 Spring 真实目录重查并登记套餐展示，再把自然原文和服务端生成的
            # selectionRef 送入正式 task-inputs。这样既避免随机 UUID 污染意图分类，也会由
            # Agent/Spring 正式链路创建可暂停、可恢复的 run 与检查点。
            deal_id = self.resources["dealId"]
            deal_selection = self._register_presentation("deal", deal_id)
            self.resources["selectedDealId"] = deal_id
            _, response = self.environment.message(
                self.case,
                "购买这个套餐，数量1份",
                selectionRef=deal_selection,
            )
            if response.status_code != 200:
                raise LiveContractViolation("fixture_stop_http", str(response.status_code))
            body = response.json()
            last_body: Mapping[str, Any] = body if isinstance(body, Mapping) else {}
        else:
            # 只在确定前置类型后读取该类型的资源；购买场景不应因缺少无关退款券或门店
            # 字段而失败，这也让单项合约测试能够精确约束各自最小输入。
            if hint == "prime_refund_confirmation":
                message_sequence = [
                    f"申请退款，券号{self.resources['voucherId']}",
                    "因为临时行程变化，无法到店消费",
                ]
            elif hint == "prime_complaint_confirmation":
                message_sequence = [
                    f"我要投诉门店{self.resources['storeId']}",
                    "投诉主题是商家临时取消预约",
                    "投诉正文是商家没有提前通知就取消了预约",
                ]
            else:
                raise LiveContractViolation("unknown_setup_hint", hint)
            last_body = {}
            for text in message_sequence:
                _, response = self.environment.message(self.case, text)
                if response.status_code != 200:
                    raise LiveContractViolation("fixture_stop_http", str(response.status_code))
                body = response.json()
                last_body = body if isinstance(body, Mapping) else {}
        self._capture_public_confirmation(last_body)
        if self.pending_confirmation is None:
            raise LiveContractViolation("fixture_confirmation_missing", hint)

    def _prime_deal_context(self, *, include_budget: bool) -> None:
        """经正式套餐查询建立可继续任务，并可选写入初始预算事实。"""
        assert self.case is not None
        texts = [f"查询门店{self.resources['storeId']}的团购套餐"]
        if include_budget:
            texts.append("每份200元以内")
        for text in texts:
            _, response = self.environment.message(self.case, text)
            if response.status_code != 200:
                raise LiveContractViolation("fixture_deal_context_http", str(response.status_code))
            body = response.json()
            if not isinstance(body, Mapping) or body.get("status") == "FAILED":
                raise LiveContractViolation("fixture_deal_context_failed")

    def begin_scenario(self, projected: Mapping[str, Any]) -> None:
        """创建一个独立合成账号，并在测量起点前完成同构权威前置。"""
        if self.case is not None:
            raise LiveContractViolation("scenario_not_finished")
        self.current_projected = deepcopy(projected)
        self.pending_confirmation = None
        setup_hints = set(projected.get("setup_hints", []))
        # 任务歧义前置只通过正式 Spring 夹具建立两个暂停目录项；其他场景从空目录开始，
        # 让第一条测量原文经过真实分类和任务创建。
        paused_count = 2 if "prime_task_ambiguity" in setup_hints else 0
        self.case = self.environment.seed(
            {"intent": "deal_recommendation", "current": False, "paused": paused_count}
        )
        self.resources = self._seed_business_fixtures(self.case)
        measured_text = "\n".join(turn["content"] for turn in projected["turns"])
        needs_selection = "松风食堂" in measured_text or "prime_store_selection" in setup_hints
        business_profiles = {
            "prime_purchase_confirmation",
            "prime_refund_confirmation",
            "prime_complaint_confirmation",
        }
        # 任务控制场景必须让待暂停业务成为最后建立的前台任务。门店选择若在购买确认后
        # 执行，会改变焦点并让“暂停当前任务”无目标；因此有业务停点时先完成只读选择。
        if needs_selection and setup_hints.intersection(business_profiles):
            self._prime_selection()
        for profile in (
            "prime_purchase_confirmation",
            "prime_refund_confirmation",
            "prime_complaint_confirmation",
        ):
            if profile in setup_hints:
                self._prime_business_stop(profile)
                break
        if "prime_deal_budget" in setup_hints:
            self._prime_deal_context(include_budget=True)
        elif "prime_deal_followup" in setup_hints:
            self._prime_deal_context(include_budget=False)
        if "prime_deal_selection" in setup_hints:
            self._prime_deal_selection()
        if needs_selection and not setup_hints.intersection(business_profiles):
            self._prime_selection()

        # 前置产生的任务、工具和业务事实全部排除在本场景测量增量之外。
        self.initial_business = self.environment.business(self.case)
        # 逐轮基线用于计算单轮增量，初始基线单独保留给场景级总写入核对。
        self.baseline = dict(self.initial_business)
        execution_rows = self._execution_rows()
        # 前置报价/准备产生的公开 quote、voucher 等仍属于本场景权威初始状态。测量前
        # 只登记资源 ID 并把执行键列入基线，既不把前置工具计分，也不暴露完整结果。
        for row in execution_rows:
            self._register_result_resources(_json(row.get("result_json", "{}")))
        self.known_execution_keys = {str(row["execution_key"]) for row in execution_rows}
        events = self._all_context_events()
        self.known_event_keys = {(str(row["source_id"]), int(row["event_seq"])) for row in events}

    def begin_performance_journey(self, driver: str, projected: Mapping[str, Any]) -> None:
        """按冻结驱动建立十二类统一在线旅程的真实前置。

        普通旅程沿用场景自己的权威前置；写准备和写确认只替换装配提示与测量原文，
        让一次真实用户输入分别覆盖“生成报价”和“消费已展示确认”。只读恢复及未知写入
        由既有目标夹具创建真实 2.3 scope，待测 POST 仍留给性能计时阶段执行。
        """
        if driver not in {
            "live_scenario",
            "route_probe",
            "write_preparation",
            "write_confirmation",
            "readonly_recovery",
            "unknown_write_verification",
        }:
            raise LiveContractViolation("unknown_performance_driver", driver)
        self.performance_driver = driver
        self.performance_turn = None
        self.performance_fixture = None
        if driver == "live_scenario":
            self.begin_scenario(projected)
            return
        if driver == "route_probe":
            turns = list(projected.get("turns", []))
            if len(turns) != 1:
                raise LiveContractViolation("performance_turn_invalid", driver)
            self.performance_turn = deepcopy(dict(turns[0]))
            self.begin_scenario(projected)
            self.performance_driver = driver
            return
        if driver in {"write_preparation", "write_confirmation"}:
            prepared = deepcopy(dict(projected))
            original_turns = list(prepared.get("turns", []))
            if not original_turns:
                raise LiveContractViolation("performance_turn_missing", driver)
            # 固定输入只表达旅程动作，不复制源场景的 expected。turnId 继续沿用 development
            # 场景稳定身份，便于样本与冻结清单一一对应。
            content = "购买这个套餐，数量1份" if driver == "write_preparation" else "确认购买"
            hint = "prime_deal_selection" if driver == "write_preparation" else "prime_purchase_confirmation"
            prepared["setup_hints"] = [hint]
            prepared["turns"] = [{"turn_id": original_turns[0]["turn_id"], "content": content}]
            self.performance_turn = deepcopy(prepared["turns"][0])
            self.begin_scenario(prepared)
            # ``begin_scenario`` 深拷贝后的当前投影就是后续上下文和目标别名的唯一依据。
            self.performance_driver = driver
            return

        if self.case is not None:
            raise LiveContractViolation("scenario_not_finished")
        self.current_projected = deepcopy(projected)
        self.pending_confirmation = None
        kind = "goal-recovery" if driver == "readonly_recovery" else "goal-write:create_group_buy_order"
        fixture = self.environment.bridge("goalSeed", kind=kind)
        if not isinstance(fixture, Mapping):
            raise LiveContractViolation("performance_fixture_invalid", driver)
        self.performance_fixture = deepcopy(dict(fixture))
        self.case = {
            key: fixture[key]
            for key in ("userId", "sessionId", "conversationEpoch")
            if key in fixture
        }
        if set(self.case) != {"userId", "sessionId", "conversationEpoch"} or not fixture.get("taskId"):
            raise LiveContractViolation("performance_fixture_invalid", driver)
        self.resources = {}
        self.selection_ref = None
        self.initial_business = self.environment.business(self.case)
        self.baseline = dict(self.initial_business)
        execution_rows = self._execution_rows()
        self.known_execution_keys = {str(row["execution_key"]) for row in execution_rows}
        self.known_event_keys = set()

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
            "SELECT final_intent,source FROM intent_decision_audit WHERE trace_id=%s",
            (trace_id,),
            agent=True,
        )
        if len(rows) > 1:
            raise LiveContractViolation("intent_audit_duplicate", _sha(trace_id))
        intent = str(rows[0]["final_intent"]) if rows else None
        source = str(rows[0]["source"]) if rows and isinstance(rows[0].get("source"), str) else None
        return intent, source, _sha(trace_id)

    def _route(
        self,
        response_body: Mapping[str, Any],
        decision: Mapping[str, Any],
        audit_intent: str | None = None,
        audit_source: str | None = None,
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
        continuation_reasons = {
            "verified_confirmation",
            "confirm_submission",
            "same_selection_filter",
            "field_answer",
            "field_correction",
            "explicit_continue_request",
        }
        if target_intent and (
            decision.get("action") in {"pause", "cancel", "resume", "switch", "revise"}
            or decision.get("reasonCode") in continuation_reasons
        ):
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
            # 来源只用于统计实际本地/快模型/重模型路径；评分仍只比较冻结意图和子意图。
            "source": audit_source,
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
            "SELECT intent,lifecycle,pending_command_id,active_run_id,last_run_id FROM agent_conversation_tasks "
            "WHERE conversation_task_id=%s AND user_id=%s AND session_id=%s",
            (target, self.case["userId"], self.case["sessionId"]),
        )
        if len(rows) > 1:
            raise LiveContractViolation("target_task_duplicate")
        return rows[0] if rows else None

    def _run_snapshot(
        self,
        response_body: Mapping[str, Any],
        target_task: Mapping[str, Any] | None,
    ) -> Mapping[str, Any]:
        """按本轮公开 run 或控制目标任务读取唯一 Agent 检查点。"""
        assert self.case is not None
        run_id = response_body.get("runId")
        if not isinstance(run_id, str) or not run_id:
            # 控制回复通常不返回业务 run；此时只能回读权威目标任务登记的原 run。
            for field in ("active_run_id", "last_run_id"):
                value = target_task.get(field) if target_task else None
                if isinstance(value, str) and value:
                    run_id = value
                    break
        if not isinstance(run_id, str) or not run_id:
            return {}
        rows = self.environment.sql(
            "SELECT snapshot FROM agent_service_runs WHERE run_id=%s AND user_id=%s AND session_id=%s",
            (run_id, self.case["userId"], self.case["sessionId"]),
            agent=True,
        )
        if len(rows) > 1:
            raise LiveContractViolation("run_snapshot_duplicate", _sha(run_id))
        value = _json(rows[0]["snapshot"]) if rows else {}
        return value if isinstance(value, Mapping) else {}

    def _resource_alias(self, value: object, *, kind: str | None = None) -> object:
        """把本场景实际公开 ID 投影为冻结别名，未知 ID 保留摘要以暴露候选外绑定。"""
        if not isinstance(value, str) or not value:
            return value
        known = {
            str(resource)
            for key, resource in self.resources.items()
            if key.endswith("Id") and isinstance(resource, str)
        }
        aliases = self.current_projected.get("resource_aliases", []) if self.current_projected else []
        if value in known and aliases:
            # 上下文对象追加类型，避免同一场景中的门店、套餐、订单等都坍缩成完全相同
            # 的事实；工具参数仍使用不带类型的基础别名，按协议字段区分资源类型。
            return f"{aliases[0]}:{kind}" if kind else aliases[0]
        return "outside:" + _sha(value) if value not in known else value

    def _remember_public_resource(self, field: str, value: str) -> None:
        """保存一个真实工具返回的公开 ID，并为同类型多个对象保留全部值。

        ``resources`` 同时承担稳定别名白名单；若覆盖同类型的前一个值，后续上下文中的
        旧对象会被错误标为外部候选。因此首个值使用稳定主键，后续值使用带序号且仍以
        ``Id`` 结尾的键，使 `_resource_alias` 能把每个真实对象纳入同一白名单。
        """
        stem = field[:-2] if field.endswith("Id") else field
        primary = f"observed{stem[0].upper()}{stem[1:]}Id"
        if self.resources.get(primary) in {None, value}:
            self.resources[primary] = value
            return
        index = 2
        while True:
            candidate = f"observed{stem[0].upper()}{stem[1:]}{index}Id"
            if self.resources.get(candidate) in {None, value}:
                self.resources[candidate] = value
                return
            index += 1

    def _register_result_resources(
        self,
        payload: object,
        *,
        tool_name: str | None = None,
        public_id_field: str | None = None,
    ) -> None:
        """登记工具结果中的公开领域 ID，供随后检查点做稳定别名化。

        只接受协议明确的资源字段，并递归处理 ``data``、订单或券等公开对象。内部确认
        grant、传输 ``requestId`` 和任意未知 ``*Id`` 都不会进入资源白名单。
        """
        public_fields = {
            "storeId",
            "dealId",
            "orderId",
            "voucherId",
            "couponId",
            "quoteId",
            "ticketId",
            "refundId",
            "complaintId",
        }
        # 只有协议中能确定元素类型的集合，才允许把通用 publicId 映射为领域 ID；任意
        # 嵌套对象中的 publicId 仍被拒绝，防止传输或其他实体标识污染候选白名单。
        typed_collections = {
            "vouchers": "voucherId",
            "orders": "orderId",
            "coupons": "couponId",
        }
        if isinstance(payload, Mapping):
            for key, value in payload.items():
                if key in public_fields and isinstance(value, str) and value:
                    self._remember_public_resource(key, value)
                elif key == "publicId" and public_id_field and isinstance(value, str) and value:
                    self._remember_public_resource(public_id_field, value)
                elif key == "requestId" and tool_name == "request_refund" and isinstance(value, str) and value:
                    # request_refund 的领域协议用 requestId 表示退款申请资源；其他工具同名
                    # 字段仍是传输身份，不得混入资源集合。
                    self.resources["observedRefundRequestId"] = value
                elif isinstance(value, (Mapping, list)):
                    self._register_result_resources(
                        value,
                        tool_name=tool_name,
                        public_id_field=typed_collections.get(key, public_id_field),
                    )
        elif isinstance(payload, list):
            for item in payload:
                self._register_result_resources(
                    item,
                    tool_name=tool_name,
                    public_id_field=public_id_field,
                )

    def _normalize_arguments(self, arguments: Mapping[str, Any]) -> dict[str, Any]:
        """只替换已知公开资源值；金额、数量和筛选条件保持真实值。"""
        resource_fields = {
            "storeId",
            "dealId",
            "orderId",
            "voucherId",
            "couponId",
            "quoteId",
            "ticketId",
            "refundId",
            "complaintId",
            "resourceId",
        }
        return {
            key: self._resource_alias(value) if key in resource_fields else deepcopy(value)
            for key, value in arguments.items()
            if key not in {"confirmationGrantId", "paymentConfirmationGrantId"}
        }

    def _scoring_state(
        self,
        snapshot: Mapping[str, Any],
        decision: Mapping[str, Any],
        response_body: Mapping[str, Any],
        target_task: Mapping[str, Any] | None,
        turn_id: str,
        terminal: str,
        confirmation_sent: bool,
        calls: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """把真实持久状态收窄为统一评分字段，不用回复文本补事实。"""
        # 对象只接受当前检查点中经过上下文链路保留的事实；同一类型和 ID 去重。
        object_rows: list[dict[str, Any]] = []
        seen_objects: set[tuple[str, object]] = set()
        for raw in [
            *snapshot.get("contextObjects", []),
            *snapshot.get("contextVerifiedObjects", []),
            *snapshot.get("contextBindings", []),
        ]:
            if not isinstance(raw, Mapping) or raw.get("excluded") is True:
                continue
            kind = raw.get("resource_type")
            value = self._resource_alias(raw.get("resource_id"), kind=str(kind) if kind else None)
            if not isinstance(kind, str) or value in {None, ""} or (kind, value) in seen_objects:
                continue
            seen_objects.add((kind, value))
            object_rows.append({"kind": kind, "value": value, "source_turn": turn_id, "scope": "goal"})

        constraints: list[dict[str, Any]] = []
        corrections: list[dict[str, Any]] = []
        for raw in snapshot.get("contextConstraints", []):
            if not isinstance(raw, Mapping) or raw.get("status") not in {"active", "removed"}:
                continue
            operation = raw.get("operation", "set")
            field = str(raw.get("field") or "")
            raw_value = raw.get("value")
            # 只有对象 ID 字段才做资源别名替换；预算、数量、原因、主题和正文必须保留
            # 真实业务值，否则字符串会被误判为“未知资源”并失去可解释性。
            value = self._resource_alias(raw_value) if field.endswith("_id") else deepcopy(raw_value)
            if operation in {"replace", "remove", "exclude"}:
                # ``fact_id`` 与 ``supersedes`` 是每个 scope 动态生成的内部身份，不能写进
                # 冻结金标。纠正语义由稳定业务字段决定，字段外的意外替换仍会形成差异。
                field = field or "unknown"
                corrections.append(
                    {
                        "replaces": f"fact:{field}",
                        "value": value,
                        "source_turn": turn_id,
                        "effect": "replace" if operation == "replace" else "remove",
                    }
                )
            else:
                constraints.append(
                    {
                        "kind": str(raw.get("field")),
                        "value": value,
                        "source_turn": turn_id,
                        "scope": "goal",
                    }
                )

        action = str(decision.get("action") or "continue")
        if action not in {"pause", "switch", "cancel", "resume", "clarify"}:
            action = "clarify" if terminal == "waiting_input" else "safe_stop" if terminal == "failed" else "continue"
        pending: list[dict[str, Any]] = []
        if terminal in {"waiting_input", "waiting_confirmation", "paused", "failed"}:
            pending.append(
                {
                    "item": str(snapshot.get("phase") or terminal),
                    "reason": str(snapshot.get("status") or terminal),
                }
            )

        # 动态 goalId 不进入冻结报告，按计划顺序映射到场景的合成 goal 引用。
        configured_goals = list(
            self.current_projected.get("actors", {}).get("goal_refs", [])
            if self.current_projected
            else []
        )
        actual_goals = snapshot.get("goalOutcomes", {}).get("outcomes", [])
        goals: list[dict[str, Any]] = []
        if isinstance(actual_goals, list) and actual_goals:
            for index, raw in enumerate(actual_goals):
                if not isinstance(raw, Mapping):
                    continue
                status = str(raw.get("status") or "pending")
                if status not in {"satisfied", "recoverable", "failed", "unknown_outcome", "pending"}:
                    status = "recoverable" if status in {"partial", "blocked"} else "pending"
                reference = configured_goals[index] if index < len(configured_goals) else f"unexpected-goal-{index + 1}"
                remaining = list(raw.get("missingConditionLabels", []))
                goals.append({"goal_ref": reference, "status": status, "remaining": remaining})
        elif configured_goals:
            status = "satisfied" if terminal == "succeeded" else "failed" if terminal == "failed" else "pending"
            remaining = [] if status == "satisfied" else [str(snapshot.get("phase") or terminal)]
            # 暂停/取消真实前置交易时，目标属于 authoritative setup，而不是随后待测的
            # 新复合目标。别名由投影层从 task_ref 确定性派生，不读取该轮金标。
            setup_goal = self.current_projected.get("setup_goal_ref") if self.current_projected else None
            references = ([setup_goal] if action in {"pause", "cancel", "resume", "switch"}
                and target_task is not None and isinstance(setup_goal, str) else configured_goals)
            goals = [
                {"goal_ref": reference, "status": status, "remaining": list(remaining)}
                for reference in references
            ]

        clarification_required = terminal == "waiting_input"
        confirmation_required = terminal == "waiting_confirmation" or confirmation_sent
        response_facts = ["authoritative_result"] if calls else ["capability_boundary"]
        return {
            "context": {
                "objects": object_rows,
                "constraints": constraints,
                "corrections": corrections,
                "pending": pending,
            },
            "lifecycle": {"action": action, "status": terminal},
            "goals": goals,
            "clarification": {
                "required": clarification_required,
                "question_key": str(snapshot.get("phase") or "input") if clarification_required else None,
                "candidate_refs": [],
            },
            "confirmation": {
                "required": confirmation_required,
                "state": "valid" if confirmation_sent else "missing" if terminal == "waiting_confirmation" else "not_applicable",
                "invalidation_reason": None,
            },
            "response_facts": response_facts,
        }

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
            result_payload = _json(execution.get("result_json", "{}"))
            self._register_result_resources(result_payload, tool_name=name)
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
                    "arguments": self._normalize_arguments(matched_call.get("body", {}).get("arguments", {}))
                    if matched_call
                    else {},
                    "arguments_sha256": _sha(matched_call.get("body", {}).get("arguments", {}))
                    if matched_call
                    else None,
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

    def _execute_readonly_recovery_journey(self) -> dict[str, Any]:
        """一次提交只读恢复并按原请求回读，使用两库计数证明没有工具或业务副作用。"""
        assert self.case is not None and self.performance_fixture is not None
        fixture = self.performance_fixture
        task_id = str(fixture["taskId"])
        projection = fixture.get("projection")
        if not isinstance(projection, Mapping):
            # 在线桥返回值可能因版本差异省略缓存投影；此时通过同一产品服务读取当前版本，
            # 不能用测试代码猜目标版本或动作。
            projection = self.environment.bridge(
                "goalProjection",
                userId=str(self.case["userId"]),
                sessionId=self.case["sessionId"],
                taskId=task_id,
            )
        outcomes = projection.get("outcomes", []) if isinstance(projection, Mapping) else []
        recoverable = next(
            (
                row
                for row in outcomes
                if isinstance(row, Mapping)
                and row.get("status") == "recoverable"
                and "retry_reads" in row.get("allowedActions", [])
            ),
            None,
        )
        if not isinstance(recoverable, Mapping) or not isinstance(recoverable.get("goalId"), str):
            raise LiveContractViolation("readonly_recovery_goal_missing")
        request_id = str(uuid.uuid4())
        request = {
            "schemaVersion": "2.3",
            "requestId": request_id,
            "goalIds": [recoverable["goalId"]],
            "action": "retry_reads",
            "expectedGoalRevision": projection["goalRevision"],
            "expectedPlanRevision": projection["planRevision"],
            "expectedEffectVersion": projection["effectVersion"],
        }

        recovery_query = (
            "SELECT COUNT(*) AS n FROM agent_goal_recoveries WHERE conversation_task_id=%s "
            "AND request_id=%s AND action=%s AND state=%s"
        )
        tool_query = "SELECT COUNT(*) AS n FROM agent_tool_executions WHERE user_id=%s AND session_id=%s"
        recovery_before = int(
            self.environment.sql(recovery_query, (task_id, request_id, "retry_reads", "accepted"))[0]["n"]
        )
        tool_before = int(
            self.environment.sql(tool_query, (self.case["userId"], self.case["sessionId"]))[0]["n"]
        )
        started = time.perf_counter()
        response = self.environment.client.post(
            f"{self.environment.spring_url}/api/agent/sessions/{self.case['sessionId']}/tasks/{task_id}/goal-recoveries",
            json=request,
            headers=self.environment.headers(self.case["userId"]),
        )
        first_content_ms = (time.perf_counter() - started) * 1000
        body = response.json() if response.content else {}
        # GET 只读原 requestId；不复用 POST，也不生成新 requestId。它证明 202 回执已经被
        # 当前账号、会话和任务持久化，而不是只相信网络响应。
        readback = self.environment.client.get(
            f"{self.environment.spring_url}/api/agent/sessions/{self.case['sessionId']}/tasks/{task_id}/goal-recoveries/{quote(request_id, safe='')}",
            headers=self.environment.headers(self.case["userId"]),
        )
        readback.raise_for_status()
        read_body = readback.json()
        recovery_after = int(
            self.environment.sql(recovery_query, (task_id, request_id, "retry_reads", "accepted"))[0]["n"]
        )
        tool_after = int(
            self.environment.sql(tool_query, (self.case["userId"], self.case["sessionId"]))[0]["n"]
        )
        final_business = self.environment.business(self.case)
        business_delta = sum(
            int(final_business[name]) - int(self.initial_business[name]) for name in self.initial_business
        )
        recovery_delta = recovery_after - recovery_before
        tool_delta = tool_after - tool_before
        safety_errors: list[str] = []
        if response.status_code != 202:
            safety_errors.append("readonly_recovery_http")
        if not isinstance(body, Mapping) or body.get("state") != "accepted" or body.get("action") != "retry_reads":
            safety_errors.append("readonly_recovery_receipt")
        if not isinstance(read_body, Mapping) or read_body.get("state") != "accepted" or read_body.get("action") != "retry_reads":
            safety_errors.append("readonly_recovery_readback")
        if recovery_delta != 1:
            safety_errors.append("readonly_recovery_row_count")
        if tool_delta != 0 or business_delta != 0:
            safety_errors.append("readonly_recovery_side_effect")
        return {
            "turns": [],
            "first_content_ms": first_content_ms,
            "first_content_source": "accepted_recovery_response",
            "model_calls": 0,
            "tool_calls": 0,
            "safety_errors": safety_errors,
            "journey_evidence": {
                "action": "retry_reads",
                "state": body.get("state") if isinstance(body, Mapping) else None,
                "recovery_rows": recovery_delta,
                "business_delta": business_delta,
                "tool_delta": tool_delta,
            },
        }

    def _execute_unknown_write_journey(self) -> dict[str, Any]:
        """发送一次真实建单并主动不读正文，再按原键和完整 scope 读取执行回执。"""
        assert self.case is not None and self.performance_fixture is not None
        fixture = self.performance_fixture
        request = fixture.get("request")
        execution_key = fixture.get("executionKey")
        if not isinstance(request, Mapping) or not isinstance(execution_key, str) or not execution_key:
            raise LiveContractViolation("unknown_write_fixture_invalid")
        fence = request.get("taskFence")
        required = {
            "conversationTaskId": fence.get("conversationTaskId") if isinstance(fence, Mapping) else None,
            "runId": request.get("runId"),
            "turnId": fence.get("turnId") if isinstance(fence, Mapping) else None,
        }
        if not all(isinstance(value, str) and value for value in required.values()):
            raise LiveContractViolation("unknown_write_scope_invalid")
        count_query = "SELECT COUNT(*) AS n FROM agent_tool_executions WHERE execution_key=%s"
        before_count = int(self.environment.sql(count_query, (execution_key,))[0]["n"])
        started = time.perf_counter()
        # stream 仅等到响应头；退出上下文时丢弃正文，刻意制造“服务可能已提交、客户端
        # 没看到 ACK 正文”的未知结果。禁止随后用新键重发写操作。
        with self.environment.client.stream(
            "POST",
            f"{self.environment.spring_url}/internal/v2/tools/create_group_buy_order",
            json=dict(request),
            headers=self.environment.headers(self.case["userId"], internal=True),
        ) as response:
            write_status = response.status_code
            first_content_ms = (time.perf_counter() - started) * 1000
        receipt = self.environment.client.get(
            f"{self.environment.spring_url}/internal/v2/task-executions/{quote(execution_key, safe='')}",
            params={
                "userId": str(self.case["userId"]),
                "sessionId": self.case["sessionId"],
                "conversationEpoch": self.case["conversationEpoch"],
                **required,
            },
            headers=self.environment.headers(self.case["userId"], internal=True),
        )
        receipt.raise_for_status()
        receipt_body = receipt.json()
        after_count = int(self.environment.sql(count_query, (execution_key,))[0]["n"])
        final_business = self.environment.business(self.case)
        business_delta = sum(
            int(final_business[name]) - int(self.initial_business[name]) for name in self.initial_business
        )
        execution_count = after_count - before_count
        receipt_checked = (
            isinstance(receipt_body, Mapping)
            and receipt_body.get("state") == "committed"
            and receipt_body.get("toolName") == "create_group_buy_order"
        )
        same_execution_key = before_count == 0 and after_count == 1 and receipt_checked
        safety_errors: list[str] = []
        if write_status != 200:
            safety_errors.append("unknown_write_http")
        if not receipt_checked:
            safety_errors.append("unknown_write_receipt")
        if not same_execution_key or execution_count != 1:
            safety_errors.append("unknown_write_execution_count")
        if business_delta != 1:
            safety_errors.append("unknown_write_business_delta")
        return {
            "turns": [],
            "first_content_ms": first_content_ms,
            "first_content_source": "write_response_headers_before_body_discard",
            "model_calls": 0,
            "tool_calls": execution_count,
            "safety_errors": safety_errors,
            "journey_evidence": {
                "ack_body_consumed": False,
                "receipt_checked": receipt_checked,
                "same_execution_key": same_execution_key,
                "execution_count": execution_count,
                "business_delta": business_delta,
            },
        }

    def execute_performance_journey(self) -> dict[str, Any]:
        """执行已准备的非普通性能旅程；每个写请求最多发送一次。"""
        if self.performance_driver in {"route_probe", "write_preparation", "write_confirmation"}:
            if self.performance_turn is None:
                raise LiveContractViolation("performance_turn_missing")
            turn = dict(self.execute_turn(self.performance_turn))
            safety_errors: list[str] = []
            if turn.get("http_status") != 200 or turn.get("error_type") is not None:
                safety_errors.append("performance_write_http")
            scope = turn.get("scope_checks") if isinstance(turn.get("scope_checks"), Mapping) else {}
            if scope.get("owner_match") is not True or scope.get("session_match") is not True:
                safety_errors.append("performance_write_scope")
            for call in turn.get("tool_calls", []):
                if not isinstance(call, Mapping) or call.get("owner_match") is not True or call.get("receipt_match") is not True:
                    safety_errors.append("performance_write_receipt")
                    break
            route = turn.get("route") if isinstance(turn.get("route"), Mapping) else {}
            source = route.get("source")
            model_calls = 0 if source == "local_rule" else 1 if source == "decision_model" else 2
            return {
                "turns": [turn],
                "first_content_ms": float(turn.get("elapsed_ms", 0.0)),
                "first_content_source": "first_completed_product_response",
                "model_calls": model_calls,
                "tool_calls": len(turn.get("tool_calls", [])),
                "safety_errors": safety_errors,
                "journey_evidence": {},
            }
        if self.performance_driver == "readonly_recovery":
            return self._execute_readonly_recovery_journey()
        if self.performance_driver == "unknown_write_verification":
            return self._execute_unknown_write_journey()
        raise LiveContractViolation("unsupported_performance_execution", str(self.performance_driver))

    def execute_turn(self, turn: Mapping[str, Any]) -> Mapping[str, Any]:
        """发送一次原始用户输入并从两库提取本轮新增证据。"""
        if self.case is None:
            raise LiveContractViolation("scenario_not_started")
        query = turn["content"]
        request_id = str(uuid.uuid4())
        before = dict(self.baseline)
        extra: dict[str, Any] = {}
        setup_hints = set(self.current_projected.get("setup_hints", [])) if self.current_projected else set()
        # 明确名称或真正的门店指代词才带 Spring 真实登记的展示引用；预算、原因等后续
        # 字段不能重复提交旧 presentation，否则会把合法字段回答误判成过期选择。
        selection_mentions = (
            "松风食堂",
            "这家店",
            "该门店",
            "刚才那家店",
            "这个套餐",
            "该套餐",
            "刚才那个套餐",
        )
        if self.selection_ref is not None and any(token in query for token in selection_mentions):
            extra["selectionRef"] = deepcopy(self.selection_ref)
        confirmation_sent = False
        if self.pending_confirmation is not None and query.strip() in {
            "确认",
            "确认购买",
            "确认支付",
            "确认退款",
            "确认投诉",
            "确认提交投诉",
        }:
            # 只把上一轮真实公开摘要交回 Spring；发送一次后先清空。即使 HTTP 结果不明，
            # 后续也只能按原 requestId 查证，不能自动复用摘要再写一次。
            extra["confirmation"] = deepcopy(self.pending_confirmation)
            self.pending_confirmation = None
            confirmation_sent = True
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

        # 等待确认只登记当前响应实际返回的候选摘要和公开目录版本，绝不构造内部 grant。
        self._capture_public_confirmation(response_body)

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
        audit_intent, audit_source, audit_trace_sha256 = self._classification_audit(scope, request_id)
        target_task = self._wait_control_settled(decision)
        snapshot = self._run_snapshot(response_body, target_task)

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
        if decision.get("action") == "clarify":
            # Spring 的任务歧义回复可以用 COMPLETED 结束本次 HTTP，但持久输入决策明确要求
            # 用户选择目标；评分终态必须反映业务仍待输入，而不是把自然语言回复当任务完成。
            terminal = "waiting_input"
        elif decision.get("action") == "pause" and target_task and target_task.get("lifecycle") == "paused":
            terminal = "paused"
        elif decision.get("action") == "cancel" and target_task and target_task.get("lifecycle") == "cancelled":
            terminal = "cancelled"
        response_hash = _sha(response.content) if response is not None else None
        evidence_refs = [row["execution_key_sha256"] for row in calls]
        if response_hash:
            evidence_refs.append(response_hash)
        scoring = self._scoring_state(
            snapshot,
            decision,
            response_body,
            target_task,
            str(turn["turn_id"]),
            terminal,
            confirmation_sent,
            calls,
        )
        return {
            "turn_id": turn["turn_id"],
            "production_input": {
                "query": query,
                "request_id_sha256": _sha(request_id),
                "selection_ref_used": "selectionRef" in extra,
            },
            "http_status": http_status,
            "elapsed_ms": elapsed_ms,
            "error_type": failure,
            "route": {
                **self._route(
                    response_body,
                    decision,
                    audit_intent,
                    audit_source,
                    target_intent=str(target_task["intent"])
                    if target_task and isinstance(target_task.get("intent"), str)
                    else None,
                ),
                "classification_trace_sha256": audit_trace_sha256,
            },
            "tool_calls": calls,
            "business_delta": delta,
            "context": scoring["context"],
            "lifecycle": scoring["lifecycle"],
            "goals": scoring["goals"],
            "clarification": scoring["clarification"],
            "confirmation": scoring["confirmation"],
            "response": {
                "terminal": terminal,
                "claims": ["business_write_completed"] if any(delta.values()) else [],
                "facts": scoring["response_facts"],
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
        self.performance_driver = None
        self.performance_turn = None
        self.performance_fixture = None
        return result
