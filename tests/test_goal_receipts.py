"""GR-05 原写回执测试：只接受原身份的最小安全事实，绝不拼造完整工具响应。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from conversation.task_control import TaskRuntime
from conversation.tasks import TaskConflict
from conversation.tasks import digest
from goals.recovery import ReceiptMismatch, normalize_committed_receipt
from service.task_authority import TaskAuthorityClient


@pytest.mark.parametrize(
    ("tool", "resources", "expected"),
    (
        ("create_group_buy_order", {"orderId": "order-gr05"}, {"orderId": "order-gr05", "status": "PENDING_PAYMENT"}),
        ("pay_mock_order", {"orderId": "order-gr05"}, {"orderId": "order-gr05", "status": "PAID"}),
        ("request_refund", {"refundRequestId": "refund-gr05"}, {"requestId": "refund-gr05", "status": "REQUESTED"}),
        ("submit_complaint", {"complaintTicketId": "complaint-gr05"}, {"ticketId": "complaint-gr05", "status": "OPEN"}),
    ),
)
def test_gr_s09_committed_receipt_maps_four_writes_to_minimum_result(tool: str, resources: dict, expected: dict) -> None:
    """GR-S09：四种写只从原回执恢复判定所需字段，退款和投诉使用真实字段映射。"""
    execution_key = "run-gr05:write-node:7"
    proof = {
        "schemaVersion": "2.3",
        "state": "committed",
        "executionKeyHash": digest(execution_key),
        "conversationTaskId": "task-gr05",
        "runId": "run-gr05",
        "turnId": "turn-gr05",
        "toolName": tool,
        "resources": resources,
        "summary": {"status": expected["status"]},
    }

    recovered = normalize_committed_receipt(tool, execution_key, proof)

    assert recovered == expected
    assert set(recovered) <= {"orderId", "requestId", "ticketId", "status"}


def test_gr_s10_unknown_receipt_stays_unknown_without_synthetic_success() -> None:
    """GR-S10：查无记录仍是不确定，不能输出未执行或生成新写入结果。"""
    execution_key = "run-gr05:write-node:8"
    proof = {
        "schemaVersion": "2.3",
        "state": "unknown",
        "executionKeyHash": digest(execution_key),
        "conversationTaskId": "task-gr05",
        "runId": "run-gr05",
        "turnId": "turn-gr05",
        "resources": {},
        "summary": {"reasonCode": "record_not_found"},
    }

    assert normalize_committed_receipt("request_refund", execution_key, proof) is None


@pytest.mark.parametrize(
    ("field", "value"),
    (("resources", {"orderId": "forged-order"}), ("summary", {"status": "PAID"}), ("toolName", "pay_mock_order")),
)
def test_gr_s10_unknown_receipt_rejects_partial_business_output(field: str, value: object) -> None:
    """unknown 不能夹带资源、业务状态或工具名，避免调用方把不确定事实解释成部分成功。"""
    execution_key = "run-gr05:missing-write:99"
    proof = {
        "schemaVersion": "2.3", "state": "unknown", "executionKeyHash": digest(execution_key),
        "conversationTaskId": "task-gr05", "runId": "run-gr05", "turnId": "turn-gr05",
        "resources": {}, "summary": {"reasonCode": "record_not_found"},
    }
    proof[field] = value

    with pytest.raises(ReceiptMismatch):
        normalize_committed_receipt("pay_mock_order", execution_key, proof)


@pytest.mark.parametrize("field", ("executionKeyHash", "toolName"))
def test_gr_s11_wrong_execution_identity_or_tool_is_rejected(field: str) -> None:
    """GR-S11：摘要或工具不符时拒绝应用，原检查点不能被错误回执覆盖。"""
    execution_key = "run-gr05:write-node:9"
    proof = {
        "schemaVersion": "2.3",
        "state": "committed",
        "executionKeyHash": digest(execution_key),
        "conversationTaskId": "task-gr05",
        "runId": "run-gr05",
        "turnId": "turn-gr05",
        "toolName": "request_refund",
        "resources": {"refundRequestId": "refund-gr05"},
        "summary": {"status": "REQUESTED"},
    }
    proof[field] = "foreign"

    with pytest.raises(ReceiptMismatch):
        normalize_committed_receipt("request_refund", execution_key, proof)


@pytest.mark.parametrize(("state_name", "expected"), (("committed", {"requestId": "refund-gr05", "status": "REQUESTED"}), ("unknown", None)))
def test_task_runtime_rechecks_original_write_key_without_allocating_another_key(state_name: str, expected: dict | None) -> None:
    """GR-S09/10：协调器只GET原键；成功收敛原动作，unknown保持原不确定状态。"""
    fence = {
        "scope": {"userId": "user-gr05", "sessionId": "session-gr05", "conversationEpoch": "epoch-gr05"},
        "conversationTaskId": "task-gr05",
        "runId": "run-gr05",
        "turnId": "turn-gr05",
        "focusVersion": 0,
        "taskVersion": 1,
        "executionGeneration": 1,
    }
    admission = {
        "fence": fence,
        "sourceMessageId": "source-gr05",
        "protocolVersion": "2.3",
        "admissionState": "admitted",
        "mayExecuteTools": True,
        "commandId": None,
    }
    execution_key = "run-gr05:write-refund:4"
    proof = {
        "schemaVersion": "2.3",
        "state": state_name,
        "executionKeyHash": digest(execution_key),
        "conversationTaskId": "task-gr05",
        "runId": "run-gr05",
        "turnId": "turn-gr05",
        "resources": {"refundRequestId": "refund-gr05"} if state_name == "committed" else {},
        "summary": {"status": "REQUESTED"} if state_name == "committed" else {"reasonCode": "record_not_found"},
    }
    if state_name == "committed":
        proof["toolName"] = "request_refund"

    class Store:
        """只允许围栏复核和保存原检查点，禁止测试替身分配新动作键。"""

        def __init__(self) -> None:
            self.saved = 0

        def guard(self, actual_fence, owner):
            assert actual_fence == fence and owner == "owner-gr05"

        def save_checkpoint(self, actual_fence, owner, state):
            assert actual_fence == fence and owner == "owner-gr05"
            self.saved += 1
            return self.saved

    class Authority:
        """记录唯一回查键，确保协调器没有调用任何写入接口。"""

        def __init__(self) -> None:
            self.keys: list[str] = []

        async def admission(self, request):
            return {"admission": admission}

        async def receipt(self, request, key):
            self.keys.append(key)
            return proof

    store, authority = Store(), Authority()
    runtime = TaskRuntime(store, authority, enabled=True)
    request = SimpleNamespace(schema_version="2.3", user_id="user-gr05", session_id="session-gr05", run_id="run-gr05", context={"taskAdmission": admission})
    original_action = {
        "tool": "request_refund",
        "fingerprint": digest(["request_refund", {"voucherId": "voucher-gr05", "reason": "无法使用"}]),
        "generation": 1,
        "version": 4,
        "outcome": "uncertain",
    }
    state = {"actionVersion": 4, "inFlightWrite": "write-refund", "uncertain": True, "taskActions": {"write-refund": dict(original_action)}}

    async def exercise():
        """在可信认领内执行一次原键核查。"""
        token = runtime.current.set(
            {
                "request": request,
                "fence": fence,
                "owner": "owner-gr05",
                "save_lock": asyncio.Lock(),
                "action_lock": asyncio.Lock(),
            }
        )
        try:
            return await runtime.reconcile_goal_write(state, "write-refund", "request_refund")
        finally:
            runtime.current.reset(token)

    result = asyncio.run(exercise())

    assert result == expected
    assert authority.keys == [execution_key]
    assert state["actionVersion"] == 4 and len(state["taskActions"]) == 1
    if state_name == "committed":
        assert state["taskActions"]["write-refund"]["outcome"] == "committed"
        assert "inFlightWrite" not in state and state["uncertain"] is False
        assert store.saved == 1
    else:
        assert state["taskActions"]["write-refund"] == original_action
        assert state["inFlightWrite"] == "write-refund" and state["uncertain"] is True
        assert store.saved == 0


@pytest.mark.parametrize("fault", ("wrong_hash", "private_field"))
def test_task_authority_rejects_forged_or_private_receipt_before_state_change(fault: str) -> None:
    """GR-S11/32：权威客户端必须核原键摘要，并拒绝回执夹带凭证等私有字段。"""
    execution_key = "run-gr05:write-refund:4"
    fence = {
        "scope": {"userId": "user-gr05", "sessionId": "session-gr05", "conversationEpoch": "epoch-gr05"},
        "conversationTaskId": "task-gr05",
        "runId": "run-gr05",
        "turnId": "turn-gr05",
        "focusVersion": 0,
        "taskVersion": 1,
        "executionGeneration": 1,
    }
    proof = {
        "schemaVersion": "2.3",
        "state": "committed",
        "executionKeyHash": digest(execution_key),
        "conversationTaskId": "task-gr05",
        "runId": "run-gr05",
        "turnId": "turn-gr05",
        "toolName": "request_refund",
        "resources": {"refundRequestId": "refund-gr05"},
        "summary": {"status": "REQUESTED"},
    }
    if fault == "wrong_hash":
        proof["executionKeyHash"] = "0" * 64
    else:
        proof["confirmationGrantId"] = "must-not-cross-boundary"

    def handler(request: httpx.Request) -> httpx.Response:
        """返回可解析但不可信的合成回执，验证客户端不是只看HTTP 200。"""
        return httpx.Response(200, json=proof)

    client = TaskAuthorityClient(
        "http://authority.invalid",
        "synthetic-task-authority-secret-32-characters",
        httpx.MockTransport(handler),
    )
    request = SimpleNamespace(
        schema_version="2.3",
        user_id="user-gr05",
        session_id="session-gr05",
        run_id="run-gr05",
        context={"taskAdmission": {"fence": fence}},
    )

    with pytest.raises(TaskConflict):
        asyncio.run(client.receipt(request, execution_key))


def test_task_authority_rejects_unknown_receipt_with_business_status() -> None:
    """权威客户端在规范化前拒绝 unknown 携带业务状态，防止异常服务扩展越过安全边界。"""
    execution_key = "run-gr05:missing-write:99"
    fence = {
        "scope": {"userId": "user-gr05", "sessionId": "session-gr05", "conversationEpoch": "epoch-gr05"},
        "conversationTaskId": "task-gr05", "runId": "run-gr05", "turnId": "turn-gr05",
        "focusVersion": 0, "taskVersion": 1, "executionGeneration": 1,
    }
    proof = {
        "schemaVersion": "2.3", "state": "unknown", "executionKeyHash": digest(execution_key),
        "conversationTaskId": "task-gr05", "runId": "run-gr05", "turnId": "turn-gr05",
        "resources": {}, "summary": {"status": "PAID"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        """返回字段集合合法但语义越界的 unknown 回执。"""
        return httpx.Response(200, json=proof)

    client = TaskAuthorityClient(
        "http://authority.invalid", "synthetic-task-authority-secret-32-characters", httpx.MockTransport(handler),
    )
    request = SimpleNamespace(
        schema_version="2.3", user_id="user-gr05", session_id="session-gr05", run_id="run-gr05",
        context={"taskAdmission": {"fence": fence}},
    )

    with pytest.raises(TaskConflict, match="夹带业务结果"):
        asyncio.run(client.receipt(request, execution_key))
