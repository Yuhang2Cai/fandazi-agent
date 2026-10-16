"""GR-06 目标修订协调红测：本地候选、Spring CAS 与 ACK 丢失必须按唯一顺序闭合。"""

import asyncio
import copy
import json
from types import SimpleNamespace

import pytest
import httpx

from conversation.tasks import TaskConflict
from service.models import ToolFailure


class Store:
    """记录候选、激活与状态更新顺序；测试替身不伪造网络或业务提交。"""

    def __init__(self):
        self.calls = []
        self.active = False

    def stage_goal_revision(self, fence, owner, request_id, expected, candidate):
        """先持久候选摘要；返回值模拟真实 TaskStore 的 pending 回执。"""
        self.calls.append(("stage", copy.deepcopy(candidate)))
        return {"requestId": request_id, "candidateHash": "a" * 64, "state": "pending"}

    def activate_goal_revision(self, fence, owner, receipt):
        """只有匹配权威回执后才激活；调用次序由断言核对。"""
        self.calls.append(("activate", copy.deepcopy(receipt)))
        self.active = True
        return {name: receipt[name] for name in ("goalRevision", "planRevision", "effectVersion")}


class Authority:
    """可选择模拟正常提交、提交后 ACK 丢失或 CAS 冲突。"""

    def __init__(self, mode):
        self.mode = mode
        self.calls = []

    async def commit_goal_revision(self, request, fence, pending, expected, candidate):
        """提交使用原 requestId；未知传输不能由调用方更换新请求重试。"""
        from service.goal_runtime import GoalRevisionUnknown

        self.calls.append(("post", pending["requestId"]))
        if self.mode == "lost_ack":
            raise GoalRevisionUnknown("合成 ACK 丢失")
        if self.mode == "conflict":
            raise TaskConflict("目标版本已变化")
        return receipt(pending)

    async def read_goal_revision(self, user_id, session_id, task_id, request_id):
        """只读原请求回执，不发送候选正文。"""
        self.calls.append(("get", request_id))
        return receipt({"requestId": request_id, "candidateHash": "a" * 64})


def receipt(pending):
    """构造与原候选摘要一致的权威提交回执。"""
    return {
        "schemaVersion": "2.3",
        "requestId": pending["requestId"],
        "state": "committed",
        "candidateHash": pending["candidateHash"],
        "goalRevision": 3,
        "planRevision": 3,
        "effectVersion": 1,
    }


def revision_case(mode):
    """建立不含真实身份或凭证的修订协调输入。"""
    from service.goal_runtime import GoalRevisionCoordinator

    store = Store()
    authority = Authority(mode)
    coordinator = GoalRevisionCoordinator(store, authority)
    request = SimpleNamespace(user_id="user-a", session_id="session-a")
    fence = {"conversationTaskId": "task-a"}
    expected = {"goalRevision": 2, "planRevision": 2, "effectVersion": 1}
    candidate = {
        "goalRevision": 3,
        "planRevision": 3,
        "effectVersion": 1,
        "goalContracts": [],
        "plan": {"nodes": []},
        "projection": {"aggregateStatus": "partial", "outcomes": []},
    }
    state = {
        "plan": {"plan_id": "old"},
        "completedTasks": {"committed": {"orderId": "order-a"}, "stale-read": {"stores": []}},
        "goalEvidenceRefs": [
            {"nodeId": "committed", "facts": {"receipt_committed": True}},
            {"nodeId": "stale-read", "facts": {"query_completed": True}},
        ],
    }
    return coordinator, store, authority, request, fence, expected, candidate, state


def test_gr_s24_lost_ack_reads_original_request_before_activation():
    """GR-S24：POST 可能已提交时只 GET 原 requestId，匹配后才替换本地活动计划。"""
    coordinator, store, authority, request, fence, expected, candidate, state = revision_case("lost_ack")
    result = asyncio.run(coordinator.apply(
        request,
        fence,
        "owner-a",
        "revision-a",
        expected,
        candidate,
        state,
        invalidated_node_ids=("stale-read",),
    ))
    assert result["state"] == "committed"
    assert authority.calls == [("post", "revision-a"), ("get", "revision-a")]
    assert [name for name, _ in store.calls] == ["stage", "activate"]
    assert state["plan"] == candidate["plan"] and "stale-read" not in state["completedTasks"]
    assert state["completedTasks"]["committed"]["orderId"] == "order-a"
    assert [row["nodeId"] for row in state["goalEvidenceRefs"]] == ["committed"]


def test_gr_s35_cas_conflict_never_overwrites_newer_local_fact():
    """GR-S35：Spring CAS 失败时不激活候选、不删检查点，也不尝试另一个 requestId。"""
    coordinator, store, authority, request, fence, expected, candidate, state = revision_case("conflict")
    before = copy.deepcopy(state)
    with pytest.raises(TaskConflict):
        asyncio.run(coordinator.apply(request, fence, "owner-a", "revision-a", expected, candidate, state, invalidated_node_ids=("stale-read",)))
    assert authority.calls == [("post", "revision-a")]
    assert [name for name, _ in store.calls] == ["stage"]
    assert store.active is False and state == before


def test_revision_activation_saves_public_projection_with_the_new_plan():
    """GR-S24：权威ACK后本地检查点一次保存新计划和同版本目标结果，不能留下新图配旧结果的崩溃窗口。"""
    coordinator, store, authority, request, fence, expected, candidate, state = revision_case("ok")
    candidate["projection"] = {
        "aggregateStatus": "partial",
        "outcomes": [{"goalId": "goal-a", "status": "pending", "goalRevision": 3,
                      "planRevision": 3, "effectVersion": 1}],
    }
    asyncio.run(coordinator.apply(request, fence, "owner-a", "revision-a", expected, candidate, state))
    assert state["goalOutcomes"] == candidate["projection"]


def test_goal_revision_updates_workflow_copy_and_claimed_authority_request() -> None:
    """偏好注入产生请求副本时，CAS 后的权威复核也必须看到新三版本，防止误判为跨任务修改。"""
    from conversation.task_control import TaskRuntime

    original = SimpleNamespace(context={"goalContext": {"goalRevision": 1}})
    workflow = SimpleNamespace(context={"goalContext": {"goalRevision": 1}})
    updated = {"goalRevision": 2, "planRevision": 2, "effectVersion": 0, "goalIds": ["g1", "g2"]}
    TaskRuntime._bind_goal_context({"request": original}, workflow, updated)
    assert original.context["goalContext"] == updated == workflow.context["goalContext"]
    assert original.context["goalContext"] is not workflow.context["goalContext"]


def test_authority_revision_client_binds_original_identity_and_distinguishes_unknown_transport():
    """GR-S24：生产管理客户端固定身份/路径；断线标未知，明确409保持CAS冲突。"""
    import jwt

    from service.goal_runtime import GoalRevisionUnknown
    from service.task_authority import TaskAuthorityClient

    seen = []

    def handler(request):
        """返回权威提交并保存实际传输，供路径、身份与正文断言。"""
        seen.append(request)
        return httpx.Response(200, json={
            "schemaVersion": "2.3", "requestId": "revision-a", "state": "committed",
            "action": "replan_remaining", "goalIds": ["goal-a"], "goalRevision": 3,
            "planRevision": 3, "effectVersion": 1, "allowedActions": [], "candidateHash": "a" * 64,
        })

    secret = "synthetic-revision-secret-" + "x" * 48
    authority = TaskAuthorityClient("https://revision.invalid", secret, httpx.MockTransport(handler))
    request = SimpleNamespace(user_id="user-a", session_id="session-a")
    # 生产认领上下文携带完整任务围栏；目标修订传输只能选择Spring协议允许的四个字段，
    # 不能把scope/runId/turnId等内部字段原样泄漏到严格HTTP正文。
    fence = {
        "conversationTaskId": "task-a", "taskVersion": 2, "focusVersion": 1, "executionGeneration": 3,
        "runId": "run-a", "turnId": "turn-a", "scope": {"conversationEpoch": "epoch-a"},
    }
    pending = {"requestId": "revision-a", "candidateHash": "a" * 64}
    expected = {"goalRevision": 2, "planRevision": 2, "effectVersion": 1}
    candidate = {"goalRevision": 3, "planRevision": 3, "effectVersion": 1, "projection": {"schemaVersion": "2.3"}}

    value = asyncio.run(authority.commit_goal_revision(request, fence, pending, expected, candidate))
    assert value["state"] == "committed" and seen[0].url.path == "/internal/v2/task-goals/revisions"
    assert set(json.loads(seen[0].content)["taskFence"]) == {
        "conversationTaskId", "taskVersion", "focusVersion", "executionGeneration"
    }
    claims = jwt.decode(seen[0].headers["Authorization"].removeprefix("Bearer "), secret, algorithms=["HS256"])
    assert claims["sub"] == request.user_id

    def timeout_handler(request):
        """网络断线没有权威否定，必须标成待回查。"""
        raise httpx.ReadTimeout("synthetic", request=request)

    timeout_authority = TaskAuthorityClient("https://revision.invalid", secret, httpx.MockTransport(timeout_handler))
    with pytest.raises(GoalRevisionUnknown):
        asyncio.run(timeout_authority.commit_goal_revision(request, fence, pending, expected, candidate))

    conflict_authority = TaskAuthorityClient("https://revision.invalid", secret, httpx.MockTransport(
        lambda _: httpx.Response(409, json={"schemaVersion": "2.3", "error": {"code": "CONFLICT"}})
    ))
    with pytest.raises(TaskConflict):
        asyncio.run(conflict_authority.commit_goal_revision(request, fence, pending, expected, candidate))


def test_task_input_23_requires_current_goal_context_but_22_rejects_it():
    """2.3 纠正必须绑定当前三版本与目标集合；兼容2.2不能悄悄接受新字段。"""
    from pydantic import ValidationError

    from service.task_inputs import TaskInputRequest

    base = {
        "scope": {"userId": "user-a", "sessionId": "session-a", "conversationEpoch": "epoch-a"},
        "requestId": "input-a",
        "query": "预算改为80元",
        "directory": {"schemaVersion": "2.2", "focusVersion": 1, "throughTaskEventId": 1, "currentTask": None, "pausedTasks": []},
        "button": None,
        "confirmationVerified": False,
        "selectedContext": None,
    }
    goal_context = {"goalRevision": 2, "planRevision": 2, "effectVersion": 1, "goalIds": ["goal-a"]}
    parsed = TaskInputRequest.model_validate({**base, "schemaVersion": "2.3", "goalContext": goal_context})
    assert parsed.goalContext.goal_ids == ("goal-a",)
    with pytest.raises(ValidationError):
        TaskInputRequest.model_validate({**base, "schemaVersion": "2.3"})
    with pytest.raises(ValidationError):
        TaskInputRequest.model_validate({**base, "schemaVersion": "2.2", "goalContext": goal_context})


def test_live_revision_only_accepts_reviewed_structured_corrections():
    """GR-S12：实时入口只把审核过的整句数量或预算转换为合同字段，任意自由文本必须澄清。"""
    from service.dag_runtime import _revision_constraints

    assert _revision_constraints("数量改为2份") == {"quantity": 2}
    assert _revision_constraints("预算不超过80元") == {"budget_max_cents": 8000}
    with pytest.raises(ToolFailure) as unsupported:
        _revision_constraints("换一家看起来更好的店")
    assert unsupported.value.code == "VALIDATION_ERROR"


def test_engine_rejects_old_protocol_revision_before_entering_residual_runtime():
    """GR-S28：即使内部状态被错误标成 revise，2.2 仍在引擎边界拒绝，不能进入残余图执行。"""
    from service.engine import RunEngine

    engine = object.__new__(RunEngine)
    engine.planner = object()
    state = {"taskInputDecision": {"action": "revise"}}
    request = SimpleNamespace(schema_version="2.2")
    with pytest.raises(ToolFailure) as rejected:
        asyncio.run(engine._dag(state, request, lambda *args, **kwargs: None))
    assert rejected.value.code == "VALIDATION_ERROR"
