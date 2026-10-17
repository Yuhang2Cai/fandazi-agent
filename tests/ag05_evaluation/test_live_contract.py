"""AG05 真实驱动的金标隔离、顺序执行和证据契约测试。"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from tests.ag05_evaluation.corpus import load_corpus_bundle
from tests.ag05_evaluation.live import project_live_scenario, run_live_scenarios
from tests.ag05_evaluation.live_backend import ProductionLiveBackend


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "ag05-end-to-end"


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


def test_selection_fixture_queries_the_exact_seeded_store_id() -> None:
    """展示前置必须查询本场景刚创建的门店 ID，不能依赖同名目录和模型筛选随机性。"""
    captured: list[str] = []

    class Response:
        """返回带真实展示引用形状的最小 HTTP 响应。"""

        status_code = 200

        @staticmethod
        def json():
            """卡片身份与本场景资源一致。"""
            return {
                "cards": [
                    {
                        "type": "store",
                        "resourceId": "store-seeded",
                        "presentation": {"presentationId": "p", "version": 1, "ordinal": 1},
                    }
                ]
            }

    class Environment:
        """只记录前置发送的正式原文。"""

        @staticmethod
        def message(case, text):
            """返回一次成功详情卡，不模拟评分或业务写入。"""
            captured.append(text)
            return "request", Response()

    backend = ProductionLiveBackend.__new__(ProductionLiveBackend)
    backend.environment = Environment()
    backend.case = {"userId": 1, "sessionId": "session"}
    backend.resources = {"storeId": "store-seeded"}

    backend._prime_selection()

    assert captured == ["查询门店 store-seeded 的详情"]
    assert backend.resources["selectedStoreId"] == "store-seeded"
