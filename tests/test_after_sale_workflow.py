"""Task8 售后状态机回归：运行真实服务入口、暂停恢复与 DAG，仅隔离模型和外部工具网络。"""

import copy
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from service.app import create_app
from service.engine import RunEngine
from service.models import ToolFailure
from tests.test_agent_service_api import Classifier, Extractor, MemoryStore, Tools, build, events, send
from tests.test_agent_service_dag import CompositeClassifier, Planner
from tests.test_agent_service_reads import deal_row
from dag.models import DAGTask


class AfterSaleTools(Tools):
    """合成工具边界记录所有调用，只有测试显式选择的失败分支会抛出稳定错误。"""

    def __init__(self, failure=None):
        """注入失败工具名/异常，不访问真实订单或在生产路径提供模拟响应。"""
        super().__init__()
        self.failure = failure

    async def invoke(self, name, payload, request, task_id, action_version=1):
        """先记录可观察的调用，再返回准备/投诉/只读结果，便于断言失败后没有扩大写入。"""
        if self.failure and name == self.failure[0]:
            self.calls.append((name, copy.deepcopy(payload), request.run_id, task_id))
            raise self.failure[1]
        if name in {"prepare_complaint", "submit_complaint", "query_faq", "list_deal_packages"}:
            self.calls.append((name, copy.deepcopy(payload), request.run_id, task_id))
            if name == "prepare_complaint":
                return dict(orderId=payload.get("orderId", ""), confirmationGrantId="private-complaint-reference",
                            confirmationExpiresAt="2030-01-01T00:00:00Z", confirmationRuleVersion="complaint-v1")
            if name == "submit_complaint":
                return dict(ticketId="fixture-ticket", status="OPEN", subject=payload["subject"], createdAt="2026-10-01T00:00:00Z")
            if name == "query_faq":
                return {"faqs": [dict(id="refund", question="退款规则", answer="隔离规则答案") ]}
            return {"deals": [deal_row()]}
        return await super().invoke(name, payload, request, task_id, action_version)


def complaint_app(store=None, tools=None):
    """复用已验证接口装配，只更换投诉分类和隔离工具；重建时使用同一可信仓库。"""
    return build("complaint", store=store, tools=tools or AfterSaleTools())


@pytest.mark.parametrize("invalid", ["   ", "理" * 501], ids=["blank", "over_limit"])
def test_invalid_user_reason_reprompts_and_does_not_poison_checkpoint(invalid):
    """空白或过长原因属于可纠正输入，不应使任务失败或把坏槽位写入持久化状态。"""
    client, secret, store, tools, _ = build()
    events(send(client, secret, "申请退款"))
    events(send(client, secret, "选择团购券 fixture-voucher-1"))
    rejected = events(send(client, secret, invalid))
    assert rejected[-1]["eventType"] == "input_required"
    assert rejected[-1]["status"] == "waiting_input"
    assert rejected[-1]["payload"]["inputKey"] == "reason"
    assert "reason" not in store.load("fixture-run")["slots"]
    assert not any(call[0] == "prepare_refund" for call in tools.calls)
    corrected = events(send(client, secret, "行程变更"))
    assert corrected[-1]["eventType"] == "confirmation_required"


def test_complaint_pauses_restores_and_requires_trusted_confirmation():
    """主题与正文分轮收集，重建进程后不重新分类，只有可信确认才提交一张待处理工单。"""
    client, secret, store, tools, classifier = complaint_app()
    first = events(send(client, secret, "我要投诉"))
    assert first[-1]["payload"]["inputKey"] == "subject"
    assert events(send(client, secret, "商家服务"))[-1]["payload"]["inputKey"] == "description"
    prepared = events(send(client, secret, "预约后未按约提供服务"))
    assert prepared[-1]["eventType"] == "confirmation_required"
    assert "private-complaint-reference" not in str(prepared)
    restored, next_secret, _, _, next_classifier = complaint_app(store, tools)
    # 普通文本“确认”不是模型授权；未附 Spring 可信确认时再次展示同一摘要，不执行写操作。
    assert events(send(restored, next_secret, "确认"))[-1]["eventType"] == "confirmation_required"
    assert not any(call[0] == "submit_complaint" for call in tools.calls)
    done = events(send(restored, next_secret, "确认投诉", confirmed=True))
    assert done[-1]["status"] == "succeeded" and "等待" in done[-1]["payload"]["message"]
    assert sum(call[0] == "submit_complaint" for call in tools.calls) == 1
    assert len(classifier.calls) == 1 and not next_classifier.calls


@pytest.mark.parametrize("phase,value", [("subject", "类" * 256), ("description", "文" * 2001)], ids=["subject_over_limit", "description_over_limit"])
def test_invalid_complaint_input_keeps_form_waiting(phase, value):
    """投诉主题/描述超长时提示补充，同一输入框可改正，不能误创建工单或泄漏验证正文。"""
    client, secret, store, tools, _ = complaint_app()
    events(send(client, secret, "投诉"))
    if phase == "description":
        events(send(client, secret, "订单问题"))
    output = events(send(client, secret, value))
    assert output[-1]["eventType"] == "input_required"
    assert output[-1]["payload"]["inputKey"] == phase
    assert phase not in store.load("fixture-run")["slots"]
    assert not any(call[0] == "prepare_complaint" for call in tools.calls)


def test_expired_confirmation_never_submits_refund():
    """截止时间来自已保存准备事实；过期即拒绝，不能把用户确认作为复活旧凭证的理由。"""
    client, secret, store, tools, _ = build()
    events(send(client, secret, "申请退款"))
    events(send(client, secret, "选择团购券 fixture-voucher-1"))
    events(send(client, secret, "行程调整"))
    state = store.load("fixture-run")
    state["prepared"]["confirmationExpiresAt"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    store.save(state)
    output = events(send(client, secret, "确认退款", confirmed=True))
    assert output[-1]["payload"]["code"] == "EXPIRED"
    assert not any(call[0] == "request_refund" for call in tools.calls)


def test_refund_ineligibility_and_uncertain_write_never_replay():
    """资格变更由后端准备拒绝；写响应不确定时保留 inFlightWrite，后续请求不能自动重放。"""
    for name, failure in [("prepare_refund", ToolFailure("CONFLICT", "此券当前不可退款")),
                          ("request_refund", ToolFailure("DEPENDENCY_UNAVAILABLE", "提交结果待核查", uncertain=True))]:
        tools = AfterSaleTools((name, failure))
        client, secret, store, _, _ = build(tools=tools)
        events(send(client, secret, "申请退款"))
        events(send(client, secret, "选择团购券 fixture-voucher-1"))
        prepared = events(send(client, secret, "行程调整"))
        output = events(send(client, secret, "确认退款", confirmed=True)) if name == "request_refund" else prepared
        assert output[-1]["eventType"] == "error" and output[-1]["payload"]["retryable"] is False
        before = len(tools.calls)
        again = events(send(client, secret, "确认退款", confirmed=True))
        assert again[-1]["eventType"] == "error" and len(tools.calls) == before
        if name == "request_refund":
            assert store.load("fixture-run")["inFlightWrite"] == "request_refund"
            assert store.load("fixture-run")["uncertain"] is True
            assert "核查" in again[-1]["payload"]["message"]


def test_no_refundable_voucher_finishes_without_preparation():
    """无候选是正常空结果，不制造套餐卡或申请，不显示失败。"""
    tools = AfterSaleTools()
    tools.vouchers = []
    client, secret, _, _, _ = build(tools=tools)
    output = events(send(client, secret, "退款"))
    assert output[-1]["status"] == "succeeded" and "没有" in output[-1]["payload"]["message"]
    assert [call[0] for call in tools.calls] == ["list_user_vouchers"]


def test_definitively_rejected_write_does_not_become_uncertain():
    """后端明确拒绝申请时没有未知提交结果；再次请求仍拒绝终态，但不能误报待核查或重放写操作。"""
    tools = AfterSaleTools(("request_refund", ToolFailure("CONFLICT", "资格已变化，申请未提交")))
    client, secret, store, _, _ = build(tools=tools)
    events(send(client, secret, "申请退款"))
    events(send(client, secret, "选择团购券 fixture-voucher-1"))
    events(send(client, secret, "行程调整"))
    rejected = events(send(client, secret, "确认退款", confirmed=True))
    assert rejected[-1]["payload"]["code"] == "CONFLICT"
    state = store.load("fixture-run")
    # 明确失败只保存失败终态，未知写标记应清除；否则后续普通输入会被误判为提交结果丢失。
    assert state["uncertain"] is False and "inFlightWrite" not in state
    before = len(tools.calls)
    repeated = events(send(client, secret, "确认退款", confirmed=True))
    assert len(tools.calls) == before and "核查" not in repeated[-1]["payload"]["message"]


def test_composite_failure_keeps_independent_read_results_visible():
    """一个只读支路失败时独立 FAQ 继续，失败节点的下游不执行，成功事实仍在聊天流可见。"""
    tasks = (DAGTask("faq", "faq", "query_faq", {"question": "退款"}),
             DAGTask("deals", "deal_recommendation", "list_deal_packages", {"storeId": "fixture-store"}),
             DAGTask("detail", "store_info", "get_store_detail", {"storeId": "fixture-store"}, ("deals",)))
    tools = AfterSaleTools(("list_deal_packages", ToolFailure("DEPENDENCY_UNAVAILABLE", "套餐暂不可用", True)))
    engine = RunEngine(CompositeClassifier(), Extractor(), tools, MemoryStore(), Planner(tasks))
    secret = uuid.uuid4().hex + uuid.uuid4().hex
    client = TestClient(create_app(engine=engine, internal_secret=secret))
    output = events(send(client, secret, "查退款规则并推荐火锅套餐"))
    assert output[-1]["eventType"] == "error"
    assert any(item["eventType"] == "text_delta" and "隔离规则答案" in item["payload"]["delta"] for item in output)
    assert {call[0] for call in tools.calls} == {"query_faq", "list_deal_packages"}
    # 面向用户的进度不能复用包含协议字段和适配说明的工具文档，状态仍取实际执行事件。
    labels = {item["payload"]["label"] for item in output if item["eventType"] == "progress"}
    assert "查询平台帮助" in labels
    assert not any("keyword" in label or "faqs" in label for label in labels)


class CityContextPlanner(Planner):
    """复现无城市上下文时模型猜缩写；补充后从受控上下文取值，不访问真实模型。"""

    def __init__(self):
        """记录每轮请求，便于检查追问期间未持久化未经校验的计划。"""
        super().__init__(())

    async def plan(self, request, retry_feedback=()):
        """保留原始目标并模拟两条独立只读支路；城市必须来自后端上下文或用户本轮补充。"""
        from dag.models import DAGPlan

        self.calls.append(request)
        context = json.loads(request.query.split("\n可信页面资源：", 1)[1])
        city = context.get("cityCode", "sh")
        tasks = (DAGTask("stores", "store_recommendation", "search_stores", {"cityCode": city}),
                 DAGTask("faq", "faq", "query_faq", {"question": "退款规则"}))
        # 使用活动新版测试夹具的显式目标关联；保留本测试原有城市追问与重启验收条件。
        isolated = await Planner(tasks).plan(request, retry_feedback)
        return isolated


class CityContextTools(AfterSaleTools):
    """只返回空门店和真实形状的 FAQ 隔离事实，不能用假餐厅掩盖没有结果。"""

    async def invoke(self, name, payload, request, task_id, action_version=1):
        """记录城市查询参数；空目录属于正常只读结果，不产生任何写操作。"""
        if name == "search_stores":
            self.calls.append((name, copy.deepcopy(payload), request.run_id, task_id))
            return {"stores": []}
        return await super().invoke(name, payload, request, task_id, action_version)


def city_context_app(store=None, tools=None, planner=None):
    """构建真正服务入口并复用仓库，测试跨进程追问恢复时不重新分类。"""
    store, tools, planner = store or MemoryStore(), tools or CityContextTools(), planner or CityContextPlanner()
    classifier = CompositeClassifier()
    secret = uuid.uuid4().hex + uuid.uuid4().hex
    engine = RunEngine(classifier, Extractor(), tools, store, planner)
    return TestClient(create_app(engine=engine, internal_secret=secret)), secret, store, tools, planner, classifier


@pytest.mark.parametrize("invalid", ["   ", "市" * 21], ids=["blank_city", "long_city"])
def test_composite_missing_city_reprompts_without_guessed_query(invalid):
    """复合请求没有可信城市时必须先追问；无效补充不能污染槽位、生成检查点或执行工具。"""
    client, secret, store, tools, planner, _ = city_context_app()
    initial = events(send(client, secret, "查退款规则并推荐火锅套餐"))
    assert initial[-1]["eventType"] == "input_required"
    assert initial[-1]["payload"]["inputKey"] == "cityCode"
    state = store.load("fixture-run")
    assert state["status"] == "waiting_input" and "plan" not in state and not tools.calls
    rejected = events(send(client, secret, invalid))
    assert rejected[-1]["eventType"] == "input_required" and "cityCode" not in store.load("fixture-run")["slots"]
    assert len(planner.calls) == 1 and not tools.calls


def test_composite_city_resume_replans_original_goals_after_restart():
    """进程重建后用户补充城市，保留两项原始目标并重新校验；只读空结果不会变成假推荐。"""
    client, secret, store, tools, planner, classifier = city_context_app()
    assert events(send(client, secret, "查退款规则并推荐火锅套餐"))[-1]["eventType"] == "input_required"
    restored, next_secret, _, _, next_planner, next_classifier = city_context_app(store, tools)
    done = events(send(restored, next_secret, "fixture-city"))
    assert done[-1]["status"] == "succeeded" and "隔离规则答案" in done[-1]["payload"]["message"]
    assert {call[0] for call in tools.calls} == {"search_stores", "query_faq"}
    assert next(call[1] for call in tools.calls if call[0] == "search_stores") == {"cityCode": "fixture-city"}
    assert "查退款规则并推荐火锅套餐" in next_planner.calls[0].query
    assert len(classifier.calls) == 1 and not next_classifier.calls and len(planner.calls) == 1


def test_composite_city_pause_can_be_cancelled_without_any_tools():
    """补城市前取消只结束任务，不执行独立 FAQ 或门店查询，更不会提交交易。"""
    client, secret, _, tools, _, _ = city_context_app()
    events(send(client, secret, "查退款规则并推荐火锅套餐"))
    cancelled = events(send(client, secret, "取消"))
    assert cancelled[-1]["status"] == "cancelled" and not tools.calls
