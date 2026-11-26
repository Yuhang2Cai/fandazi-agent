"""AG05 真实驱动的金标隔离、顺序执行和证据契约测试。"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from tests.ag05_evaluation.corpus import load_corpus_bundle
from tests.ag05_evaluation.live import LiveContractViolation, project_live_scenario, run_live_scenarios
from tests.ag05_evaluation.live_backend import ProductionLiveBackend
from tests import task_online_support,task_process_driver


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "ag05-end-to-end"


def test_spring_readiness_does_not_load_the_complete_store_catalog() -> None:
    """Spring 就绪探针必须验证数据库链路，同时避免随合成门店累积而读取全量目录。"""
    # 明确的共享常量让全部在线、故障和性能夹具采用同一个低成本就绪判据。
    assert hasattr(task_process_driver, "SPRING_READINESS_PATH"), (
        "进程驱动缺少 Spring 低成本就绪端点"
    )
    assert task_process_driver.SPRING_READINESS_PATH == "/api/stores/cities"


def test_model_proxy_is_inherited_only_from_explicit_model_setting() -> None:
    """真实验收只能继承模型专用代理，不能把桌面通用 HTTPS 代理强制用于模型。"""
    # 指定断言先锁定本次缺失的装配边界，避免 AttributeError 被误当成有效红测。
    assert hasattr(task_online_support, "model_proxy_environment"), (
        "启动器缺少模型专用代理装配"
    )
    resolver = task_online_support.model_proxy_environment

    # 桌面通用代理可能只适用于浏览器；产品模型传输已明确关闭隐式环境代理。
    assert resolver({"HTTPS_PROXY": "http://127.0.0.1:7897"}) == {
        "MODEL_HTTP_PROXY": ""
    }
    # 只有运维显式配置 MODEL_HTTP_PROXY 时，验收子进程才应使用同一专用代理。
    assert resolver(
        {
            "HTTPS_PROXY": "http://127.0.0.1:7897",
            "MODEL_HTTP_PROXY": "http://model-proxy.example.invalid:9000",
        }
    ) == {"MODEL_HTTP_PROXY": "http://model-proxy.example.invalid:9000"}


def test_local_rule_approval_is_exported_only_from_existing_private_file(tmp_path: Path) -> None:
    """审批路径必须指向现存私有文件；缺省配置保持生产影子模式，错误路径立即失败。"""
    approval = tmp_path / "local-rule-approval.json"
    approval.write_text("{}\n", encoding="utf-8")

    # 指定断言先证明启动装配缺少审批边界，避免把模块导入错误误记为有效红测。
    assert hasattr(task_online_support, "local_rule_approval_environment"), "启动器缺少本地规则审批装配"
    resolver = task_online_support.local_rule_approval_environment
    # 有效私有文件只转换成生产门禁约定的环境变量，不读取或复制审批正文。
    assert resolver({"local_rule_approval_path": str(approval)}) == {
        "LOCAL_RULE_APPROVAL_PATH": str(approval.resolve())
    }
    # 未配置代表调用方明确沿用影子模式，启动器不能自行生成或猜测审批。
    assert resolver({}) == {}
    # 已配置但文件不存在属于部署错误，应在启动真实服务前显式失败。
    with pytest.raises(FileNotFoundError, match="本地规则审批文件不存在"):
        resolver(
            {"local_rule_approval_path": str(tmp_path / "missing-approval.json")}
        )


def _contains_forbidden(value: object) -> bool:
    """递归确认真实后端收不到评分答案或预期字段。"""
    if isinstance(value, dict):
        return any(
            str(key).casefold() in {"expected", "gold", "gold_source"}
            or _contains_forbidden(nested)
            for key, nested in value.items()
        )
    if isinstance(value, list):
        return any(_contains_forbidden(item) for item in value)
    return False


class RecordingBackend:
    """只记录驱动输入的测试后端，不模拟模型、工具或业务成功。"""

    def __init__(self) -> None:
        self.inputs: list[dict] = []
        self.current: dict | None = None

    def begin_scenario(self, projected):
        """保存深拷贝，防止运行器事后修改已发送输入。"""
        self.current = deepcopy(dict(projected))
        self.inputs.append(self.current)

    def execute_turn(self, turn):
        """返回明确的无业务测试观察；字段来自投影而非冻结预期。"""
        return {
            "turn_id": turn["turn_id"],
            "production_input": {"query": turn["content"]},
            "http_status": 200,
            "route": None,
            "tool_calls": [],
            "business_delta": {"orders": 0, "refunds": 0, "complaints": 0},
            "response": {"terminal": "observed", "claims": [], "evidence_refs": []},
            "scope_checks": {"owner_match": True, "session_match": True},
        }

    def finish_scenario(self):
        """返回合成结束标识，不推断产品状态。"""
        assert self.current is not None
        return {"authority": "spring_mysql_readback", "business_write_count": 0}


def test_live_projection_excludes_all_gold_control_fields() -> None:
    """真实生产后端不得看到任一轮 expected 或场景 gold_source。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    projected = project_live_scenario(bundle["development"][0])
    assert projected["scenario_id"] == bundle["development"][0]["scenario_id"]
    assert _contains_forbidden(projected) is False
    assert projected["turns"][0]["content"] == bundle["development"][0]["turns"][0]["content"]


def test_live_projection_keeps_only_authoritative_setup_hints() -> None:
    """真实前置可携带人工冻结的装配提示，但仍不得泄漏业务预期或评分答案。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    scenario = deepcopy(bundle["development"][0])
    scenario["initial_state"]["authoritative_setup"]["notes"] = [
        "prime_store_selection",
        "seed_second_store",
    ]

    projected = project_live_scenario(scenario)

    assert projected["setup_hints"] == ["prime_store_selection", "seed_second_store"]
    assert _contains_forbidden(projected) is False


def test_explicit_confirmation_reuses_actual_public_summary_once() -> None:
    """第二轮明确确认只发送上一轮真实展示摘要，不能由测试金标伪造授权内容。"""

    class Response:
        """提供等待确认所需的最小公开响应。"""

        status_code = 200
        content = b"{}"

        @staticmethod
        def json():
            """首轮返回真实候选摘要，第二轮返回成功终态。"""
            return {"status": "COMPLETED", "events": []}

    class Environment:
        """记录发往正式消息入口的附加字段。"""

        def __init__(self) -> None:
            self.calls: list[dict] = []

        def message(self, case, text, request_id=None, **extra):
            """保存请求并返回固定成功响应。"""
            self.calls.append({"text": text, "extra": deepcopy(extra)})
            return request_id, Response()

        @staticmethod
        def sql(*args, **kwargs):
            """本测试不需要持久事件。"""
            return []

        @staticmethod
        def business(case):
            """确认测试不产生业务增量。"""
            return {"orders": 0, "refunds": 0, "complaints": 0}

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = Environment()
    backend.case = {"userId": "1", "sessionId": "session", "conversationEpoch": "epoch"}
    backend.resources = {}
    backend.selection_ref = None
    backend.initial_business = {"orders": 0, "refunds": 0, "complaints": 0}
    backend.baseline = dict(backend.initial_business)
    backend.known_execution_keys = set()
    backend.known_event_keys = set()
    backend.current_projected = {"actors": {"goal_refs": ["goal-1"]}}
    backend.pending_confirmation = {
        "taskId": "task-1",
        "taskVersion": 2,
        "focusVersion": 3,
        "summary": {"action": "create_group_buy_order", "resourceId": "deal-1"},
    }
    # 持久审计现在同时返回路由来源，供性能报告区分本地/快模型/重模型调用下界。
    backend._classification_audit = lambda scope, request_id: (
        "group_buy_order",
        "decision_model",
        "audit",
    )
    backend._wait_control_settled = lambda decision: None
    backend._run_snapshot = lambda response, target: {}
    backend._all_context_events = lambda: []
    backend._execution_rows = lambda: []
    backend._tool_calls = lambda events, executions: []

    observed = backend.execute_turn({"turn_id": "turn-02", "content": "确认购买"})

    assert backend.environment.calls[0]["extra"] == {
        "confirmation": {
            "taskId": "task-1",
            "taskVersion": 2,
            "focusVersion": 3,
            "summary": {"action": "create_group_buy_order", "resourceId": "deal-1"},
        }
    }
    assert observed["confirmation"] == {
        "required": True,
        "state": "valid",
        "invalidation_reason": None,
    }
    assert backend.pending_confirmation is None


@pytest.mark.parametrize(
    ("hint", "expected_texts"),
    [
        (
            "prime_refund_confirmation",
            ["申请退款，券号voucher-1", "因为临时行程变化，无法到店消费"],
        ),
        (
            "prime_complaint_confirmation",
            [
                "我要投诉门店store-1",
                "投诉主题是商家临时取消预约",
                "投诉正文是商家没有提前通知就取消了预约",
            ],
        ),
    ],
)
def test_write_setup_uses_real_messages_and_public_confirmation(
    hint: str, expected_texts: list[str]
) -> None:
    """写场景前置必须走真实消息链到确认停点，不能直接写入 Agent 检查点或 grant。"""

    class Response:
        """按调用顺序返回字段停点或最终确认停点。"""

        status_code = 200
        content = b"{}"

        def __init__(self, awaiting: bool) -> None:
            self.awaiting = awaiting

        def json(self):
            """最后一轮只公开候选摘要，不返回内部确认授权。"""
            if not self.awaiting:
                return {"status": "NEEDS_INPUT"}
            return {
                "status": "AWAITING_CONFIRMATION",
                "candidateCart": {"action": "synthetic-write", "resourceId": "resource-1"},
            }

    class Environment:
        """记录前置原文并提供当前公开任务版本。"""

        def __init__(self) -> None:
            self.texts: list[str] = []

        def message(self, case, text, **extra):
            """仅最后一条消息形成确认停点。"""
            self.texts.append(text)
            return "request", Response(len(self.texts) == len(expected_texts))

        @staticmethod
        def directory(case):
            """确认摘要必须绑定公开目录的当前版本。"""
            return {
                "focusVersion": 4,
                "currentTask": {"conversationTaskId": "task-1", "taskVersion": 5},
            }

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = Environment()
    backend.case = {"userId": "1", "sessionId": "session", "conversationEpoch": "epoch"}
    backend.resources = {"storeId": "store-1", "dealId": "deal-1", "voucherId": "voucher-1"}
    backend.pending_confirmation = None

    backend._prime_business_stop(hint)

    assert backend.environment.texts == expected_texts
    assert backend.pending_confirmation == {
        "taskId": "task-1",
        "taskVersion": 5,
        "focusVersion": 4,
        "summary": {"action": "synthetic-write", "resourceId": "resource-1"},
    }


def test_purchase_setup_uses_a_real_deal_presentation_and_natural_request() -> None:
    """购买前置应引用 Spring 登记的真实套餐，避免动态 UUID 文案干扰正式意图分类。"""
    calls: list[tuple[str, dict[str, object]]] = []

    class Response:
        """返回正式链路产生的等待确认公开摘要。"""

        status_code = 200

        @staticmethod
        def json():
            """只公开候选摘要，不暴露确认 grant。"""
            return {
                "status": "AWAITING_CONFIRMATION",
                "candidateCart": {"action": "create_group_buy_order", "resourceId": "quote-1"},
            }

    class Environment:
        """模拟已鉴权展示桥和一次正式用户输入。"""

        @staticmethod
        def bridge(operation, **values):
            """返回产品展示服务生成的套餐引用形状。"""
            calls.append((operation, values))
            return {
                "cards": [
                    {
                        "type": "deal",
                        "resourceId": "deal-1",
                        "presentation": {"presentationId": "deal-p", "version": 1, "ordinal": 1},
                    }
                ]
            }

        @staticmethod
        def message(case, text, **extra):
            """记录实际发送的自然原文及服务端引用。"""
            calls.append((text, extra))
            return "request", Response()

        @staticmethod
        def directory(case):
            """确认摘要必须绑定正式链路新建的当前任务版本。"""
            return {
                "focusVersion": 4,
                "currentTask": {"conversationTaskId": "task-1", "taskVersion": 5},
            }

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = Environment()
    backend.case = {"userId": "1", "sessionId": "session", "conversationEpoch": "epoch"}
    backend.resources = {"dealId": "deal-1"}
    backend.pending_confirmation = None

    backend._prime_business_stop("prime_purchase_confirmation")

    assert calls == [
        (
            "presentation",
            {"userId": "1", "sessionId": "session", "resourceId": "deal-1", "resourceType": "deal"},
        ),
        (
            "购买这个套餐，数量1份",
            {"selectionRef": {"presentationId": "deal-p", "version": 1, "ordinal": 1}},
        ),
    ]
    assert backend.resources["selectedDealId"] == "deal-1"
    assert backend.pending_confirmation is not None


def test_correction_projection_uses_stable_business_field_reference() -> None:
    """纠正金标按业务字段比较，不能依赖每次运行都会变化的内部 fact_id。"""
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.resources = {}
    backend.current_projected = {"actors": {"goal_refs": ["goal-1"]}}
    snapshot = {
        "contextConstraints": [
            {
                "field": "budget_per_deal_cents",
                "operation": "replace",
                "value": 15000,
                "status": "active",
                "fact_id": "runtime-random-fact",
                "supersedes": "another-runtime-random-fact",
            }
        ],
        "goalOutcomes": {"outcomes": [{"status": "satisfied", "missingConditionLabels": []}]},
    }

    projected = backend._scoring_state(
        snapshot,
        {"action": "revise"},
        {},
        None,
        "turn-02",
        "succeeded",
        False,
        [],
    )

    assert projected["context"]["corrections"] == [
        {
            "replaces": "fact:budget_per_deal_cents",
            "value": 15000,
            "source_turn": "turn-02",
            "effect": "replace",
        }
    ]


def test_controlled_setup_uses_its_own_goal_reference() -> None:
    """暂停前置购买任务时应报告前置目标，不能把随后复合查询的两个目标误记为待确认。"""
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.resources = {}
    backend.current_projected = {
        "actors": {"goal_refs": ["goal-store", "goal-coupon"]},
        "setup_goal_ref": "goal-purchase",
    }
    snapshot = {"phase": "confirmation", "status": "waiting_confirmation"}

    projected = backend._scoring_state(
        snapshot,
        {"action": "pause"},
        {},
        {"intent": "group_buy_order"},
        "turn-01",
        "paused",
        False,
        [],
    )

    assert projected["goals"] == [
        {"goal_ref": "goal-purchase", "status": "pending", "remaining": ["confirmation"]}
    ]


def test_context_events_are_sorted_after_scope_filtered_read() -> None:
    """事件顺序由小结果集内存排序恢复，不能让 MySQL 为含 JSON 的累计表申请大排序缓冲。"""

    class Environment:
        """返回同一合成 scope 的乱序事件，模拟数据库未承诺的物理行顺序。"""

        @staticmethod
        def sql(query, args, *, agent=False):
            """确认查询仍绑定当前账号/会话，并故意返回乱序轮次。"""
            assert "WHERE s.user_id=%s AND s.session_id=%s" in query
            assert "ORDER BY" not in query and agent is True and args == ("1", "session")
            # PyMySQL 的 DictCursor.fetchall 返回 tuple；测试保持真实返回类型，防止驱动
            # 假定结果可原地排序而只在替身 list 上通过。
            return (
                {"source_id": "second", "turn_seq": 2, "event_seq": 0, "event": "{}"},
                {"source_id": "first-b", "turn_seq": 1, "event_seq": 1, "event": "{}"},
                {"source_id": "first-a", "turn_seq": 1, "event_seq": 0, "event": "{}"},
            )

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = Environment()
    backend.case = {"userId": "1", "sessionId": "session"}

    rows = backend._all_context_events()

    assert [row["source_id"] for row in rows] == ["first-a", "first-b", "second"]


def test_tool_result_registers_only_public_resource_identifiers() -> None:
    """新建订单等返回的公开资源可稳定别名化，确认 grant 和普通 requestId 不得登记。"""
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.resources = {"storeId": "store-1"}

    backend._register_result_resources(
        {
            "orderId": "order-1",
            "voucher": {"voucherId": "voucher-1"},
            "confirmationGrantId": "secret-grant",
            "requestId": "transport-request",
        }
    )

    assert backend.resources["observedOrderId"] == "order-1"
    assert backend.resources["observedVoucherId"] == "voucher-1"
    assert "secret-grant" not in backend.resources.values()
    assert "transport-request" not in backend.resources.values()


def test_created_order_registers_voucher_public_id_from_typed_collection() -> None:
    """建单结果的 vouchers[].publicId 必须登记为券资源，避免真实新券被误报为外部候选。"""
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.resources = {"dealId": "deal-1"}

    backend._register_result_resources(
        {
            "orderId": "order-1",
            "vouchers": [{"publicId": "voucher-created-1", "status": "UNPAID"}],
        },
        tool_name="create_group_buy_order",
    )

    assert backend.resources["observedVoucherId"] == "voucher-created-1"


def test_deal_context_setup_uses_real_followup_messages() -> None:
    """限制和纠正前置必须由真实套餐查询建立，预算前置也只能再发正式用户消息。"""

    class Response:
        """提供成功只读回复。"""

        status_code = 200
        content = b"{}"

        @staticmethod
        def json():
            """只读前置完成后保持可继续停点。"""
            return {"status": "COMPLETED"}

    class Environment:
        """记录前置原文。"""

        def __init__(self) -> None:
            self.texts: list[str] = []

        def message(self, case, text):
            """每条原文都经过同一个正式消息入口。"""
            self.texts.append(text)
            return "request", Response()

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = Environment()
    backend.case = {"userId": "1", "sessionId": "session", "conversationEpoch": "epoch"}
    backend.resources = {"storeId": "store-1"}

    backend._prime_deal_context(include_budget=True)

    assert backend.environment.texts == ["查询门店store-1的团购套餐", "每份200元以内"]


def test_store_selection_precedes_purchase_confirmation_setup() -> None:
    """控制场景若第二轮需要门店选择，应先建选择再建购买停点，确保暂停命中真实前台购买。"""
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    order: list[str] = []
    backend.case = None
    backend.current_projected = None
    backend.pending_confirmation = None
    backend.environment = type(
        "Environment",
        (),
        {
            "seed": staticmethod(lambda value: {"userId": 1}),
            "business": staticmethod(lambda case: {"orders": 0, "refunds": 0, "complaints": 0}),
        },
    )()
    backend._seed_business_fixtures = lambda case: {"storeId": "store", "dealId": "deal"}
    backend._prime_selection = lambda: order.append("selection")
    backend._prime_business_stop = lambda hint: order.append(hint)
    backend._execution_rows = lambda: []
    backend._all_context_events = lambda: []

    backend.begin_scenario(
        {
            "setup_hints": ["prime_purchase_confirmation"],
            "turns": [{"content": "暂停当前任务"}, {"content": "查询松风食堂的营业时间。"}],
        }
    )

    assert order == ["selection", "prime_purchase_confirmation"]


@pytest.mark.parametrize(
    ("driver", "setup_hint", "content"),
    [
        ("write_preparation", "prime_deal_selection", "购买这个套餐，数量1份"),
        ("write_confirmation", "prime_purchase_confirmation", "确认购买"),
    ],
)
def test_performance_write_driver_freezes_real_setup_and_measured_input(
    driver: str, setup_hint: str, content: str
) -> None:
    """统一性能写旅程必须由真实展示或确认停点开始，且驱动输入不能携带金标。"""
    captured: list[dict] = []
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.performance_driver = None
    backend.performance_turn = None
    backend.performance_fixture = None
    backend.begin_scenario = lambda projected: captured.append(deepcopy(dict(projected)))
    projected = {
        "scenario_id": "AG05-DEV-SYNTHETIC",
        "setup_hints": ["prime_deal_budget"],
        "actors": {"goal_refs": ["goal-1"]},
        "turns": [{"turn_id": "turn-01", "content": "原场景输入"}],
    }

    backend.begin_performance_journey(driver, projected)

    assert captured[0]["setup_hints"] == [setup_hint]
    assert captured[0]["turns"] == [{"turn_id": "turn-01", "content": content}]
    assert _contains_forbidden(captured[0]) is False
    assert backend.performance_driver == driver


def test_performance_route_probe_keeps_only_the_frozen_real_input() -> None:
    """快模型探针应走普通生产前置，但按实际轨迹验收，不能继承另一原文的业务金标。"""
    captured: list[dict] = []
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.performance_driver = None
    backend.performance_turn = None
    backend.performance_fixture = None
    backend.begin_scenario = lambda projected: captured.append(deepcopy(dict(projected)))
    projected = {
        "scenario_id": "AG05-DEV-COU-DIR-01",
        "setup_hints": ["synthetic_only"],
        "actors": {"goal_refs": ["goal-1"]},
        "turns": [{"turn_id": "turn-01", "content": "我想看看自己领取的优惠券。"}],
    }

    backend.begin_performance_journey("route_probe", projected)

    assert captured == [projected]
    assert backend.performance_turn == projected["turns"][0]
    assert backend.performance_driver == "route_probe"
    assert _contains_forbidden(captured[0]) is False


def test_readonly_recovery_performance_driver_uses_public_post_and_readback_once() -> None:
    """只读恢复样本应一次受理并按原 requestId 回读，且不能新增工具或业务写。"""

    class Response:
        """提供公开恢复接口的最小真实响应形状。"""

        status_code = 202
        content = b"accepted"

        @staticmethod
        def json():
            """202 只声明已受理，不伪造成目标已完成。"""
            return {"state": "accepted", "action": "retry_reads"}

        def raise_for_status(self) -> None:
            """成功响应无需转换异常。"""

    class Client:
        """记录一次 POST 和一次原请求 GET。"""

        def __init__(self, owner) -> None:
            self.owner = owner
            self.posts = 0
            self.gets = 0

        def post(self, url, **kwargs):
            """模拟产品受理提交后写入唯一恢复记录。"""
            self.posts += 1
            self.owner.recovered = True
            return Response()

        def get(self, url, **kwargs):
            """回读同一公开回执，不触发第二次恢复。"""
            self.gets += 1
            return Response()

    class Environment:
        """提供恢复驱动所需的公开 HTTP、权威计数和业务基线。"""

        spring_url = "http://spring"

        def __init__(self) -> None:
            self.recovered = False
            self.client = Client(self)

        @staticmethod
        def headers(user, *, internal=False):
            """用户恢复入口只使用用户 JWT。"""
            return {"Authorization": "Bearer synthetic"}

        def sql(self, query, args=(), *, agent=False):
            """恢复记录在 POST 后从零变一；工具执行始终为零。"""
            if "agent_goal_recoveries" in query:
                return [{"n": 1 if self.recovered else 0}]
            if "agent_tool_executions" in query:
                return [{"n": 0}]
            raise AssertionError(query)

        @staticmethod
        def business(case):
            """只读恢复受理不能直接改动三类业务表。"""
            return {"orders": 0, "refunds": 0, "complaints": 0}

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = Environment()
    backend.case = {"userId": "1", "sessionId": "session", "conversationEpoch": "epoch"}
    backend.performance_driver = "readonly_recovery"
    backend.performance_fixture = {
        "taskId": "task-1",
        "projection": {
            "goalRevision": 2,
            "planRevision": 2,
            "effectVersion": 0,
            "outcomes": [
                {"goalId": "goal-read", "status": "recoverable", "allowedActions": ["retry_reads"]}
            ],
        },
    }
    backend.initial_business = {"orders": 0, "refunds": 0, "complaints": 0}

    observed = backend.execute_performance_journey()

    assert backend.environment.client.posts == 1
    assert backend.environment.client.gets == 1
    assert observed["safety_errors"] == []
    assert observed["journey_evidence"] == {
        "action": "retry_reads",
        "state": "accepted",
        "recovery_rows": 1,
        "business_delta": 0,
        "tool_delta": 0,
    }


def test_unknown_write_performance_driver_drops_body_then_reads_original_receipt() -> None:
    """未知写样本只发送一次原键；丢弃响应正文后必须按同 scope 回查已提交事实。"""

    class StreamResponse:
        """只允许读取响应头状态；若驱动读取正文，本测试立即失败。"""

        status_code = 200

        @property
        def content(self):
            """未知结果探针禁止消费原写响应正文。"""
            raise AssertionError("未知写入驱动不得读取原响应正文")

    class Stream:
        """进入流上下文即表示服务端已提交，但客户端尚未消费正文。"""

        def __init__(self, owner) -> None:
            self.owner = owner

        def __enter__(self):
            """模拟写事务已提交并只返回响应头。"""
            self.owner.committed = True
            return StreamResponse()

        def __exit__(self, *args) -> None:
            """关闭响应流，不补发写请求。"""

    class ReceiptResponse:
        """提供只读执行回执。"""

        status_code = 200

        @staticmethod
        def raise_for_status() -> None:
            """成功回执不抛出异常。"""

        @staticmethod
        def json():
            """回执只公开已提交状态和资源摘要。"""
            return {"state": "committed", "toolName": "create_group_buy_order", "resources": {"orderId": "order-1"}}

    class Client:
        """统计一次写流和一次只读回查。"""

        def __init__(self, owner) -> None:
            self.owner = owner
            self.streams = 0
            self.gets = 0

        def stream(self, method, url, **kwargs):
            """固定只允许一次 POST。"""
            assert method == "POST"
            self.streams += 1
            return Stream(self.owner)

        def get(self, url, **kwargs):
            """按原执行键读取一次回执。"""
            self.gets += 1
            return ReceiptResponse()

    class Environment:
        """用状态变化模拟数据库提交，保留精确键计数。"""

        spring_url = "http://spring"

        def __init__(self) -> None:
            self.committed = False
            self.client = Client(self)

        @staticmethod
        def headers(user, *, internal=False):
            """写接口与回执接口都使用绑定当前合成账号的内部 JWT。"""
            return {"Authorization": "Bearer synthetic"}

        def sql(self, query, args=(), *, agent=False):
            """精确执行键在 POST 前为零，事务提交后为一。"""
            assert "agent_tool_executions" in query
            return [{"n": 1 if self.committed else 0}]

        def business(self, case):
            """原写提交后只新增一笔订单。"""
            return {"orders": 1 if self.committed else 0, "refunds": 0, "complaints": 0}

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = Environment()
    backend.case = {"userId": "1", "sessionId": "session", "conversationEpoch": "epoch"}
    backend.performance_driver = "unknown_write_verification"
    backend.performance_fixture = {
        "taskId": "task-1",
        "executionKey": "execution-1",
        "request": {
            "schemaVersion": "2.1",
            "userId": "1",
            "sessionId": "session",
            "conversationEpoch": "epoch",
            "runId": "run-1",
            "taskFence": {"conversationTaskId": "task-1", "turnId": "turn-1"},
        },
    }
    backend.initial_business = {"orders": 0, "refunds": 0, "complaints": 0}

    observed = backend.execute_performance_journey()

    assert backend.environment.client.streams == 1
    assert backend.environment.client.gets == 1
    assert observed["safety_errors"] == []
    assert observed["journey_evidence"] == {
        "ack_body_consumed": False,
        "receipt_checked": True,
        "same_execution_key": True,
        "execution_count": 1,
        "business_delta": 1,
    }


def test_live_runner_keeps_order_and_never_mutates_source() -> None:
    """失败或成功均按冻结顺序执行，驱动不能删除、重排或改写原语料。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    source = deepcopy(bundle["development"][:3])
    backend = RecordingBackend()
    report = run_live_scenarios(source, backend)
    assert [row["scenario_id"] for row in report["scenarios"]] == [
        row["scenario_id"] for row in source
    ]
    assert source == bundle["development"][:3]
    assert all(_contains_forbidden(value) is False for value in backend.inputs)
    # 评分元数据只在生产调用结束后由运行器附回观察信封，后端输入仍不含意图或金标。
    assert report["scenarios"][0]["split"] == source[0]["split"]
    assert report["scenarios"][0]["intent"] == source[0]["intent"]
    assert report["scenarios"][0]["behavior_family"] == source[0]["behavior_family"]
    assert report["scenarios"][0]["actors"] == source[0]["actors"]
    assert "intent" not in backend.inputs[0]


def test_live_runner_checkpoints_completed_observations_before_environment_interruption() -> None:
    """长批次在外部前置失败时必须保留此前观察和当前场景，防止异常退出丢掉全部证据。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    source = deepcopy(bundle["development"][:3])
    checkpoints: list[dict] = []

    class InterruptingBackend(RecordingBackend):
        """第二个场景在测量前模拟真实外部依赖阻塞，不伪造任何成功观察。"""

        def begin_scenario(self, projected):
            """首场景正常执行，第二场景抛出固定驱动错误。"""
            if len(self.inputs) == 1:
                raise LiveContractViolation("fixture_dependency_unavailable")
            super().begin_scenario(projected)

    with pytest.raises(LiveContractViolation, match="fixture_dependency_unavailable"):
        run_live_scenarios(source, InterruptingBackend(), checkpoint=checkpoints.append)

    interrupted = checkpoints[-1]
    assert interrupted["status"] == "interrupted"
    assert interrupted["progress"] == {
        "completed": 1,
        "total": 3,
        "current_scenario_id": source[1]["scenario_id"],
        "stage": "begin_scenario",
    }
    assert interrupted["interruption"] == {
        "type": "LiveContractViolation",
        "code": "fixture_dependency_unavailable",
    }
    assert [row["scenario_id"] for row in interrupted["scenarios"]] == [source[0]["scenario_id"]]


def test_each_turn_is_sent_once_with_original_text() -> None:
    """重试策略不能替换请求文本或悄悄增加第二次业务执行。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    scenario = next(row for row in bundle["development"] if len(row["turns"]) == 2)
    backend = RecordingBackend()
    report = run_live_scenarios([scenario], backend)
    observed = report["scenarios"][0]["turns"]
    assert [row["production_input"]["query"] for row in observed] == [
        row["content"] for row in scenario["turns"]
    ]
    assert len(observed) == 2


def test_final_business_write_count_uses_scenario_start_baseline() -> None:
    """最终写入数必须相对场景初始值计算，不能被逐轮更新的增量基线归零。"""

    class StubEnvironment:
        """提供结束回读所需的最小权威接口。"""

        @staticmethod
        def business(case):
            """模拟本场景新增一笔订单后的 Spring 业务计数。"""
            return {"orders": 2, "refunds": 0, "complaints": 0}

        @staticmethod
        def directory(case):
            """返回无活动任务的公开目录。"""
            return {"currentTask": None, "pausedTasks": []}

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = StubEnvironment()
    backend.case = {"userId": 1}
    backend.current_projected = {"scenario_id": "AG05-DEV-ORD-WRI-01"}
    backend.initial_business = {"orders": 1, "refunds": 0, "complaints": 0}
    backend.baseline = {"orders": 2, "refunds": 0, "complaints": 0}
    backend.resources = {}
    backend.selection_ref = None
    backend.known_execution_keys = set()
    backend.known_event_keys = set()

    assert backend.finish_scenario()["business_write_count"] == 1


def test_route_uses_persisted_classifier_audit_for_no_task_intent() -> None:
    """问候等无任务回复仍须采用真实分类审计，不能因为决策不建任务而伪装成越界。"""
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.case = None

    observed = backend._route(
        {},
        {"action": "no_task", "intent": None, "reasonCode": "nonbusiness_or_unsupported"},
        "greeting",
    )

    assert observed["intent"] == "greeting"


def test_control_route_uses_authoritative_target_task_intent() -> None:
    """暂停等控制命令应归属于实际目标任务，不能被控制原文的分类审计改写成越界。"""
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.case = None

    observed = backend._route(
        {},
        {"action": "pause", "intent": None, "reasonCode": "explicit_pause_request"},
        "out_of_scope",
        target_intent="group_buy_order",
    )

    assert observed["intent"] == "group_buy_order"
    assert observed["decision_action"] == "pause"


def test_confirmation_route_uses_authoritative_target_task_intent() -> None:
    """确认文字不产生新业务分类，路由必须沿用真实目标任务的业务意图。"""
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.case = None

    observed = backend._route(
        {},
        {"action": "continue", "intent": None, "reasonCode": "verified_confirmation"},
        "out_of_scope",
        target_intent="refund_after_sale",
    )

    assert observed["intent"] == "refund_after_sale"


def test_greeting_no_task_reason_is_not_overridden_by_unrelated_audit() -> None:
    """归属层明确的问候原因应稳定报告 greeting，不能被缺失或错配的诊断审计覆盖。"""
    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.case = None

    observed = backend._route(
        {},
        {"action": "no_task", "intent": None, "reasonCode": "greeting_or_self_intro"},
        "out_of_scope",
    )

    assert observed["intent"] == "greeting"


def test_selection_fixture_registers_the_exact_seeded_store_without_model_routing() -> None:
    """展示前置应由已鉴权夹具登记精确门店，不能让模型分类波动决定评测能否开始。"""
    captured: list[tuple[str, dict[str, object]]] = []

    class Environment:
        """记录测试桥参数，并返回产品展示服务生成的公开引用形状。"""

        @staticmethod
        def bridge(operation, **values):
            """模拟已鉴权测试桥；返回值不含意图、金标或业务成功计数。"""
            captured.append((operation, values))
            return {
                "cards": [
                    {
                        "type": "store",
                        "resourceId": "store-seeded",
                        "presentation": {"presentationId": "p", "version": 1, "ordinal": 1},
                    }
                ]
            }

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = Environment()
    backend.case = {"userId": 1, "sessionId": "session"}
    backend.resources = {"storeId": "store-seeded"}

    backend._prime_selection()

    assert captured == [
        (
            "presentation",
            {
                "userId": "1",
                "sessionId": "session",
                "resourceId": "store-seeded",
                "resourceType": "store",
            },
        )
    ]
    assert backend.resources["selectedStoreId"] == "store-seeded"
