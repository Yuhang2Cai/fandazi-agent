"""GR-02内部目标版本HTTP客户端测试：核可信身份、固定路径、未知提交和回执结构。"""

import asyncio
import json
import uuid

import httpx
import jwt
import pytest

from service.models import RunRequest, ToolFailure
from service.spring_client import SpringToolClient


def revision_case(handler):
    """建立合成2.3请求和HTTP记录器；测试不连接Spring或数据库。"""
    calls = []

    def record(request):
        """保存线请求后交给场景处理器，确保断言覆盖真实序列化结果。"""
        calls.append(request)
        return handler(request)

    secret = uuid.uuid4().hex + uuid.uuid4().hex
    client = SpringToolClient("https://goal-revision.invalid", secret, httpx.MockTransport(record))
    fence = {"conversationTaskId": "task-goal", "taskVersion": 2, "focusVersion": 1, "executionGeneration": 3}
    request = RunRequest(schemaVersion="2.3", userId="910001", sessionId="session-goal",
                         traceId="trace-goal", runId="run-goal", query="合成目标修订", context={})
    outcome = {"goalId": "goal-a", "description": "找到预算内门店", "status": "pending",
               "reasonCode": "awaiting_execution", "resourceSummary": None,
               "completedConditionLabels": [], "missingConditionLabels": ["store_candidates"],
               "allowedActions": [], "goalRevision": 2, "planRevision": 2, "effectVersion": 0}
    candidate = {"goalRevision": 2, "planRevision": 2, "effectVersion": 0,
                 "projection": {"schemaVersion": "2.3", "conversationTaskId": "task-goal", "taskVersion": 2,
                                "goalRevision": 2, "planRevision": 2, "effectVersion": 0,
                                "aggregateStatus": "partial", "outcomes": [outcome], "availableActions": []}}
    pending = {"requestId": "revision-a", "candidateHash": "a" * 64}
    expected = {"goalRevision": 1, "planRevision": 1, "effectVersion": 0}
    return client, secret, calls, request, fence, pending, expected, candidate


def committed():
    """返回同时满足公开恢复结果和内部候选摘要的权威回执。"""
    return {"schemaVersion": "2.3", "requestId": "revision-a", "state": "committed",
            "action": "replan_remaining", "goalIds": ["goal-a"], "goalRevision": 2,
            "planRevision": 2, "effectVersion": 0, "allowedActions": [], "candidateHash": "a" * 64}


def test_commit_goal_revision_uses_fixed_identity_path_and_candidate_hash():
    """提交只发送冻结身份、任务围栏和候选摘要，不允许模型控制URL或账号。"""
    client, secret, calls, request, fence, pending, expected, candidate = revision_case(
        lambda _: httpx.Response(200, json=committed()))
    result = asyncio.run(client.commit_goal_revision(request, fence, pending, expected, candidate))
    assert result == committed() and len(calls) == 1
    sent = calls[0]
    assert sent.url.path == "/internal/v2/task-goals/revisions"
    body = json.loads(sent.content)
    assert body["userId"] == request.user_id and body["candidateHash"] == pending["candidateHash"]
    assert body["taskFence"] == fence
    claims = jwt.decode(sent.headers["Authorization"].removeprefix("Bearer "), secret, algorithms=["HS256"])
    assert claims["sub"] == request.user_id


def test_read_goal_revision_queries_original_request_without_body():
    """ACK丢失后GET携带原requestId和作用域，不会再次提交候选。"""
    client, _, calls, *_ = revision_case(lambda _: httpx.Response(200, json=committed()))
    assert asyncio.run(client.read_goal_revision("910001", "session-goal", "task-goal", "revision-a")) == committed()
    sent = calls[0]
    assert sent.method == "GET" and sent.url.path.endswith("/revision-a") and sent.content == b""
    assert dict(sent.url.params) == {"userId": "910001", "sessionId": "session-goal", "conversationTaskId": "task-goal"}


@pytest.mark.parametrize("failure", ["timeout", "conflict", "framework_error", "malformed"])
def test_goal_revision_failure_never_fabricates_ack(failure):
    """网络未知、409及损坏回执都明确失败，Agent不能据此激活本地候选。"""
    def respond(request):
        """分别模拟已可能提交的丢响应、版本冲突和缺字段成功。"""
        if failure == "timeout":
            raise httpx.ReadTimeout("合成超时", request=request)
        if failure == "conflict":
            return httpx.Response(409, json={"schemaVersion": "2.3", "error": {"code": "CONFLICT"}})
        if failure == "framework_error":
            return httpx.Response(500, json={"status": 500, "error": "Internal Server Error"})
        value = committed();value.pop("candidateHash")
        return httpx.Response(200, json=value)

    client, _, _, request, fence, pending, expected, candidate = revision_case(respond)
    with pytest.raises(ToolFailure) as caught:
        asyncio.run(client.commit_goal_revision(request, fence, pending, expected, candidate))
    assert caught.value.code == ("CONFLICT" if failure == "conflict" else "DEPENDENCY_UNAVAILABLE")
