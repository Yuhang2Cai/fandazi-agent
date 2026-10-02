"""Task6 购买状态回归：运行真实 RunEngine，模型、Spring 工具与状态库使用显式离线边界。

本模块检查暂停恢复、分次确认、取消、过期与价格变化拒绝，不代表在线购买或数据库验收。
"""
import asyncio
import copy

import pytest

from service.engine import RunEngine
from service.models import RunRequest, ToolFailure
from tests.test_agent_service_api import Classifier, MemoryStore
from tests.test_agent_service_reads import SlotExtractor, DEAL_ID, order_row, deal_row


class PurchaseTools:
    """可控网络边界记录所有写请求，不能通过替身调用成功推断真实服务已下单。"""

    def __init__(self, *, expiry="2030-01-01T00:00:00Z", conflict=False):
        """配置授权期限或明确价格冲突，结果仅使用合成测试身份。"""
        self.expiry, self.conflict, self.calls = expiry, conflict, []

    async def invoke(self, name, payload, request, task_id, action_version=1):
        """返回契约完整摘要并记录 runId 和动作版本，确认前任何写调用均可被断言发现。"""
        self.calls.append((name, copy.deepcopy(payload), request.run_id, action_version))
        if name == "create_purchase_quote":
            return dict(quoteId="test-quote", dealId=DEAL_ID, quantity=2, totalCents=11300,
                        expiresAt="2030-01-01T00:00:00Z", dealVersion=1, confirmationGrantId="test-create-grant",
                        confirmationExpiresAt=self.expiry, confirmationRuleVersion="deal-v1")
        if name == "get_deal_detail":
            return {"deal": deal_row()}
        if self.conflict:
            raise ToolFailure("CONFLICT", "套餐价格已变化，请重新报价")
        order = order_row()
        order.update(quantity=2, totalCents=11300)
        if name == "create_group_buy_order":
            return {**order, "paymentConfirmationGrantId": "test-pay-grant", "paymentConfirmationExpiresAt": self.expiry}
        if name == "pay_mock_order":
            return {**order, "status": "PAID"}
        raise AssertionError("购买流程调用了额外工具")


def run_round(store, tools, query="购买套餐", confirmed=False):
    """每轮重建引擎并恢复同一任务，防止共享内存替代持久化暂停。"""
    engine = RunEngine(Classifier("group_buy_order"), SlotExtractor({"operation": "purchase", "dealId": DEAL_ID, "quantity": 2}), tools, store)
    request = RunRequest(schemaVersion="1.1", userId="test-owner", sessionId="test-session", runId="test-run",
                         traceId="test-trace", query=query, context={"confirmationAccepted": confirmed})
    events = []

    async def emit(kind, payload, status="running"):
        """收集实际状态机事件，检查公开摘要不得泄漏内部凭证。"""
        events.append((kind, copy.deepcopy(payload), status))

    asyncio.run(engine.execute(request, emit))
    return events


def test_purchase_pauses_then_creates_then_requires_separate_payment_confirmation():
    """两次确认各消费一个动作；恢复同一 runId，创建确认不能顺带支付。"""
    store, tools = MemoryStore(), PurchaseTools()
    first = run_round(store, tools)
    assert first[-1][0] == "confirmation_required" and len(tools.calls) == 2
    assert "confirmationGrantId" not in str(first)
    second = run_round(store, tools, "确认创建团购订单", True)
    assert second[-1][1]["summary"]["action"] == "pay_mock_order"
    assert [c[0] for c in tools.calls].count("pay_mock_order") == 0
    last = run_round(store, tools, "确认模拟支付", True)
    assert last[-1][2] == "succeeded"
    assert [c[0] for c in tools.calls].count("create_group_buy_order") == 1
    assert [c[0] for c in tools.calls].count("pay_mock_order") == 1
    assert all(c[2] == "test-run" for c in tools.calls)
    # 终态重复点击不会再次写入；具体动作键由真实客户端另行测试。
    run_round(store, tools, "确认模拟支付", True)
    assert [c[0] for c in tools.calls].count("pay_mock_order") == 1


@pytest.mark.parametrize("stage", ["create", "pay"])
def test_cancel_at_either_confirmation_never_executes_pending_write(stage):
    """创建前取消没有订单，支付前取消不支付已创建订单；取消不调用退款工具。"""
    store, tools = MemoryStore(), PurchaseTools()
    run_round(store, tools)
    if stage == "pay":
        run_round(store, tools, "确认创建团购订单", True)
    before = len(tools.calls)
    result = run_round(store, tools, "取消")
    assert len(tools.calls) == before and result[-1][2] == "cancelled"


def test_confirmation_uses_actual_grant_deadline_and_rejects_expired_write():
    """报价仍有效而凭证已过期时必须拒绝写入，不能把报价期限覆盖实际授权期限。"""
    store, tools = MemoryStore(), PurchaseTools(expiry="2020-01-01T00:00:00Z")
    first = run_round(store, tools)
    assert first[-1][1]["summary"]["expiresAt"] == tools.expiry
    result = run_round(store, tools, "确认", True)
    assert result[-1][0] == "error" and result[-1][1]["code"] == "EXPIRED"
    assert len(tools.calls) == 2


def test_price_conflict_ends_old_authorization_without_retrying_write():
    """可信后端价格冲突结束旧授权，清除不确定标记，重新购买须取得新报价与新确认。"""
    store, tools = MemoryStore(), PurchaseTools(conflict=True)
    run_round(store, tools)
    result = run_round(store, tools, "确认", True)
    assert result[-1][1]["code"] == "CONFLICT"
    assert "inFlightWrite" not in store.load("test-run")
    run_round(store, tools, "确认", True)
    assert [c[0] for c in tools.calls].count("create_group_buy_order") == 1
