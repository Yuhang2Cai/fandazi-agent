"""TL-01独立2.2协议红绿测试；旧协议保持原字节，新任务传输严格受控。"""

import hashlib
import json
import time

import jwt
import pytest
from fastapi.testclient import TestClient
from service.contracts import Contracts, ContractViolation, ROOT
from service.models import RunRequest
from tests.acceptance.models import resolve_authorized_frozen_digest


def v22_request():
    """人工编写最小合法2.2信封，不从被测Schema生成样本。"""
    scope = dict(userId="910001", sessionId="synthetic-session", conversationEpoch="synthetic-epoch")
    fence = dict(scope=scope, conversationTaskId="synthetic-conversation-task", runId="synthetic-run",
                 turnId="synthetic-turn", focusVersion=10, taskVersion=7, executionGeneration=3)
    return dict(schemaVersion="2.2", userId=scope["userId"], sessionId=scope["sessionId"],
                traceId="synthetic-trace", runId=fence["runId"], query="继续", context={
                    "conversationSource":dict(sourceMessageId="synthetic-source", conversationEpoch=scope["conversationEpoch"],
                                              turnSequence=1, historyRecorded=True),
                    "taskAdmission":dict(fence=fence, sourceMessageId="synthetic-source", protocolVersion="2.2",
                                         admissionState="admitted", mayExecuteTools=True, commandId=None)})


def test_valid_v22_request_must_be_accepted():
    """原校验器未知2.2时触发指定断言，不能把导入或配置错误当作红测。"""
    accepted = True
    try:
        Contracts().request(v22_request())
    except ContractViolation:
        accepted = False
    assert accepted, "合法2.2必须可校验"


@pytest.fixture(scope="module")
def contracts():
    """固定同一受控契约装配；测试不动态修改Schema以适应待测输出。"""
    return Contracts()


@pytest.mark.parametrize("field", ["scope", "conversationTaskId", "runId", "turnId", "focusVersion", "taskVersion", "executionGeneration"])
def test_missing_fence_field_is_rejected(contracts, field):
    """所有栅栏字段均必需，缺字段不能借旧版本的默认值通过。"""
    raw = v22_request()
    del raw["context"]["taskAdmission"]["fence"][field]
    with pytest.raises(ContractViolation):
        contracts.request(raw)


@pytest.mark.parametrize("field", ["userId", "priceCents", "confirmationGrantId", "confirmationAccepted"])
def test_admission_cannot_inject_permissions(contracts, field):
    """许可必须来自可信任务边界；嵌套多字段也不可被模型注入。"""
    raw = v22_request()
    raw["context"]["taskAdmission"][field] = "forged"
    with pytest.raises(ContractViolation):
        contracts.request(raw)


def test_legacy_hashes_and_legacy_rejection(contracts):
    """核对旧4份契约或已验收精确后继，旧2.0/2.1仍拒绝新任务字段。"""
    hashes = json.loads((ROOT / "tests/fixtures/task-lifecycle-protocol/legacy-hashes.json").read_text(encoding="utf-8"))
    for name, expected in hashes.items():
        relative = f"config/contracts/{name}"
        actual = hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
        assert resolve_authorized_frozen_digest(ROOT, relative, expected, actual) == actual
    for version in ("2.0", "2.1"):
        raw = v22_request()
        raw["schemaVersion"] = version
        with pytest.raises(ContractViolation):
            contracts.request(raw)


def test_ordinary_admission_has_no_control_command(contracts):
    """普通确认轮次可有许可而没有生命周期命令；控制不等同于所有用户输入。"""
    raw = v22_request()
    contracts.task_payload("turnAdmission", raw["context"]["taskAdmission"])
    assert raw["context"]["taskAdmission"]["commandId"] is None
    assert RunRequest.model_validate(raw).schema_version == "2.2"


def tool_request():
    """人工构造新工具读取信封；任务ID与DAG节点taskId属于不同命名空间。"""
    raw = v22_request()
    return dict(schemaVersion="2.0", userId=raw["userId"], sessionId=raw["sessionId"], traceId=raw["traceId"],
                runId=raw["runId"], taskId="dag-read-node", idempotencyKey="synthetic-key", actionVersion=1,
                taskFence=raw["context"]["taskAdmission"]["fence"], payload={})


def test_v2_tools_require_fence_and_preserve_catalog(contracts):
    """结构升级只增加传输约束；不增加工具、不改变领域payload。"""
    assert len(contracts.tools_v2["tools"]) == 17
    assert contracts.tools_v2["tools"] == contracts.tools["tools"]
    contracts.tool_request("search_stores", tool_request())
    for field in ("taskFence", "actionVersion"):
        raw = tool_request()
        del raw[field]
        with pytest.raises(ContractViolation):
            contracts.tool_request("search_stores", raw)
    for payload in ({"userId": "forged"}, {"priceCents": 1}, {"grant": "forged"}):
        raw = tool_request()
        raw["payload"] = payload
        with pytest.raises(ContractViolation):
            contracts.tool_request("search_stores", raw)
    with pytest.raises(ValueError, match="白名单"):
        contracts.tool_request("task_payment_preparation", tool_request())


def test_control_and_directory_strict_shapes(contracts):
    """控制/目录是独立入口，读取不能携带准备凭证或夹带工具请求。"""
    command = dict(requestId="synthetic-command", action="pause", targetTaskId="synthetic-task",
                   expectedTaskVersion=1, expectedFocusVersion=0)
    contracts.task_payload("taskCommandRequest", command)
    command["action"] = "pay"
    with pytest.raises(ContractViolation):
        contracts.task_payload("taskCommandRequest", command)
    directory = dict(schemaVersion="2.2", focusVersion=0, throughTaskEventId=0, currentTask=None, pausedTasks=[])
    contracts.task_payload("taskDirectory", directory)
    directory["confirmationGrantId"] = "forged"
    with pytest.raises(ContractViolation):
        contracts.task_payload("taskDirectory", directory)
    with pytest.raises(ContractViolation):
        contracts.task_payload("confirmationGrant", {})


def test_new_decision_requires_two_bounded_candidates(contracts):
    """分数仅为候选评分；来源跨度必须结构化，不能附加模型拼写的新请求。"""
    candidate = dict(controlAction="clarify", targetTaskId=None, targetTaskVersion=None, score=0.91,
                     evidence=dict(kind="text_span", start=0, end=2))
    decision = dict(candidates=[candidate, {**candidate, "score": 0.1, "controlAction": "no_task"}],
                    newRequestSpan=None, reasonCode="ambiguous")
    contracts.task_payload("taskDecision", decision)
    for mutation in ({"candidates": [candidate]}, {"newRequest": "伪造自由文本"},
                     {"candidates": [{**candidate, "score": 1.2}, candidate]}):
        with pytest.raises(ContractViolation):
            contracts.task_payload("taskDecision", {**decision, **mutation})


def test_task_event_and_control_reply_never_expose_private_fields(contracts):
    """公开控制回复有任务版本且无私有授权；缺栅栏的事件不能被发送。"""
    fence = v22_request()["context"]["taskAdmission"]["fence"]
    context = {name: fence[name] for name in ("conversationTaskId", "turnId", "taskVersion", "focusVersion", "executionGeneration")}
    event = dict(schemaVersion="2.2", eventId="synthetic-event", eventType="control_reply", runId="synthetic-run",
                 traceId="synthetic-trace", sequence=0, status="running", taskContext=context,
                 payload=dict(message="已暂停", sourceMessageId="synthetic-source"))
    contracts.event(event)
    for mutation in ({"payload": {**event["payload"], "grant": "forged"}}, {"taskContext": {}}, {"status": "succeeded"}):
        with pytest.raises(ContractViolation):
            contracts.event({**event, **mutation})


def test_v22_execution_is_closed_until_task_manager_is_wired():
    """只完成Schema时拒绝执行，不能将2.2静默落入旧业务链路。"""
    from service.app import create_app
    class UnwiredEngine:
        """任何执行触达即失败，保证503来自显式门禁而非业务异常。"""
        async def authorize(self, request):
            """本阶段不允许调度2.2，调用即构成回归。"""
            raise AssertionError("未装配不得进入授权")
    secret = "synthetic-boundary-only-secret-32-characters"
    token = jwt.encode(dict(sub="910001", exp=int(time.time()) + 60), secret, algorithm="HS256")
    with TestClient(create_app(engine=UnwiredEngine(), internal_secret=secret)) as client:
        response = client.post("/internal/v2/agent/runs", json=v22_request(), headers={"Authorization": "Bearer " + token})
    assert response.status_code == 503
    assert response.json()["detail"] == "任务生命周期执行链路尚未启用"
