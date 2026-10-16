"""GR-01 目标恢复协议红绿测试。

样例由规格直接手写，不从待测 Schema 生成；组件通过只表示版本与字段边界成立，
不代表目标判定、恢复执行或真实业务链路已经实现。
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import time

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from goals.models import GoalOutcome, GoalRecoveryRequest
from goals.settings import load_goal_settings
from conversation.tasks import TaskFence, TurnAdmission
from service.contracts import ContractViolation, Contracts
from service.models import RunRequest
from service.task_authority import TaskAuthorityClient
from conversation.tasks import TaskConflict
from tests.test_task_lifecycle_protocol import tool_request as v20_tool_request
from tests.test_task_lifecycle_protocol import v22_request


def v23_request() -> dict:
    """返回人工定义的最小 2.3 请求，目标版本来自可信 Spring 受理结果。"""
    raw = copy.deepcopy(v22_request())
    raw["schemaVersion"] = "2.3"
    raw["context"]["taskAdmission"]["protocolVersion"] = "2.3"
    raw["context"]["goalContext"] = {
        "goalRevision": 2,
        "planRevision": 3,
        "effectVersion": 1,
        "goalIds": ["goal-store", "goal-deal"],
    }
    return raw


def v21_tool_request() -> dict:
    """在原 2.0 任务信封上增加目标围栏，业务 payload 保持逐字段相同。"""
    raw = copy.deepcopy(v20_tool_request())
    raw["schemaVersion"] = "2.1"
    raw["goalFence"] = {
        "goalRevision": 2,
        "planRevision": 3,
        "effectVersion": 1,
        "goalIds": ["goal-store"],
    }
    return raw


def goal_outcome() -> dict:
    """返回最小公开目标结果；完整工具响应、执行键和确认凭证不属于公开字段。"""
    return {
        "goalId": "goal-store",
        "description": "找到符合预算的门店",
        "status": "recoverable",
        "reasonCode": "read_temporarily_unavailable",
        "resourceSummary": None,
        "completedConditionLabels": [],
        "missingConditionLabels": ["store_candidates"],
        "allowedActions": ["retry_reads", "drop_remaining"],
        "goalRevision": 2,
        "planRevision": 3,
        "effectVersion": 1,
    }


def recovery_request() -> dict:
    """返回客户端可提交的受控恢复动作；身份由登录主体提供，不出现在请求正文。"""
    return {
        "schemaVersion": "2.3",
        "requestId": "recovery-request-1",
        "goalIds": ["goal-store"],
        "action": "retry_reads",
        "expectedGoalRevision": 2,
        "expectedPlanRevision": 3,
        "expectedEffectVersion": 1,
    }


def test_v23_request_and_v21_tool_envelope_are_supported() -> None:
    """新版本必须被完整加载；未知版本失败不能被宽松降级为 2.2/2.0。"""
    contracts = Contracts()
    contracts.request(v23_request())
    assert RunRequest.model_validate(v23_request()).schema_version == "2.3"
    contracts.tool_request("search_stores", v21_tool_request())


def test_v23_nested_admission_uses_its_persisted_protocol_version() -> None:
    """2.3许可的嵌套fence没有schemaVersion；解析时必须保留其协议，不能误按2.2拒绝或要求非法字段。"""
    request = v23_request()
    admission = request["context"]["taskAdmission"]
    assert TurnAdmission.parse(admission).value["protocolVersion"] == "2.3"
    assert TaskFence.parse(admission["fence"]).value["conversationTaskId"] == admission["fence"]["conversationTaskId"]


def _authority_response(request: dict) -> dict:
    """构造 Spring 内部权威回执；外层仍是 2.2，任务协议和目标版本单独持久化返回。"""
    return {
        "schemaVersion": "2.2",
        "traceId": request["traceId"],
        "bodySha256": hashlib.sha256(request["query"].encode("utf-8")).hexdigest(),
        "source": copy.deepcopy(request["context"]["conversationSource"]),
        "admission": copy.deepcopy(request["context"]["taskAdmission"]),
        "completedResult": None,
        "protocolVersion": request["schemaVersion"],
        "goalContext": copy.deepcopy(request["context"].get("goalContext")),
    }


def _read_authority(request: dict, response: dict) -> dict:
    """通过受控 MockTransport 调用真实客户端校验，不绕过 HTTP 字段白名单。"""
    def handler(call: httpx.Request) -> httpx.Response:
        """内部测试端点只返回指定回执，避免网络和外部服务影响协议断言。"""
        assert call.url.path.endswith("/internal/v2/task-admissions/synthetic-turn")
        return httpx.Response(200, json=response)

    client = TaskAuthorityClient(
        "http://authority.invalid",
        "synthetic-task-authority-secret-32-characters",
        httpx.MockTransport(handler),
    )
    return asyncio.run(client.admission(RunRequest.model_validate(request)))


def test_v23_authority_accepts_persisted_protocol_and_exact_goal_context() -> None:
    """2.3 运行必须接受 Spring 持久化的任务协议与完全相同目标版本，才能继续真实执行。"""
    request = v23_request()
    response = _authority_response(request)
    assert _read_authority(request, response)["goalContext"] == request["context"]["goalContext"]


def test_authority_preserves_explicit_http_conflict_instead_of_masking_it_as_transport_failure() -> None:
    """权威端明确拒绝必须保留为状态冲突，防止 ``TaskConflict`` 被其 ``ValueError`` 基类再次包装。"""
    request = RunRequest.model_validate(v23_request())

    def handler(call: httpx.Request) -> httpx.Response:
        """返回可解析的409，证明客户端不会把服务端拒绝误报为连接或JSON故障。"""
        return httpx.Response(409, json={"schemaVersion": "2.2", "error": {"code": "CONFLICT"}})

    client = TaskAuthorityClient(
        "http://authority.invalid",
        "synthetic-task-authority-secret-32-characters",
        httpx.MockTransport(handler),
    )
    with pytest.raises(TaskConflict, match="权威状态暂不可用"):
        asyncio.run(client.admission(request))


def test_v23_authority_treats_goal_ids_as_an_unordered_identity_set() -> None:
    """Spring 序列化顺序变化不能误伤同一目标集合；重复或异目标仍由后续拒绝用例覆盖。"""
    request = v23_request()
    response = _authority_response(request)
    response["goalContext"]["goalIds"] = list(reversed(response["goalContext"]["goalIds"]))
    assert set(_read_authority(request, response)["goalContext"]["goalIds"]) == {"goal-store", "goal-deal"}


@pytest.mark.parametrize("fault", ["wrong_protocol", "wrong_goal", "extra_field"])
def test_v23_authority_rejects_protocol_or_goal_mismatch_and_unknown_fields(fault: str) -> None:
    """权威回执不能降级协议、替换目标身份或夹带未登记字段，避免跨任务授权。"""
    request = v23_request()
    response = _authority_response(request)
    if fault == "wrong_protocol":
        response["protocolVersion"] = "2.2"
    elif fault == "wrong_goal":
        response["goalContext"]["goalIds"] = ["foreign-goal"]
    else:
        response["confirmationGrantId"] = "forged"
    with pytest.raises(TaskConflict, match="权威"):
        _read_authority(request, response)


def test_goal_dtos_are_strict_and_reject_private_or_unknown_fields() -> None:
    """公开目标结果与恢复请求拒绝私有凭证、伪成功和未知状态。"""
    contracts = Contracts()
    contracts.goal_payload("goalOutcome", goal_outcome())
    contracts.goal_payload("goalRecoveryRequest", recovery_request())

    private = goal_outcome()
    private["confirmationGrantId"] = "forged"
    with pytest.raises(ContractViolation):
        contracts.goal_payload("goalOutcome", private)
    unknown = goal_outcome()
    unknown["status"] = "almost_done"
    with pytest.raises(ContractViolation):
        contracts.goal_payload("goalOutcome", unknown)
    forged = recovery_request()
    forged["succeeded"] = True
    with pytest.raises(ContractViolation):
        contracts.goal_payload("goalRecoveryRequest", forged)


def test_public_models_match_schema_aliases_and_reject_private_fields() -> None:
    """运行时DTO必须与权威Schema使用同一字段别名，并继续拒绝私有授权字段。"""
    outcome = GoalOutcome.model_validate(goal_outcome())
    recovery = GoalRecoveryRequest.model_validate(recovery_request())
    assert outcome.model_dump(by_alias=True, mode="json") == goal_outcome()
    assert recovery.model_dump(by_alias=True, mode="json") == recovery_request()
    with pytest.raises(ValueError):
        GoalOutcome.model_validate({**goal_outcome(), "executionKey": "private"})


@pytest.mark.parametrize("field", ["goalRevision", "planRevision", "effectVersion", "goalIds"])
def test_goal_context_and_goal_fence_require_every_version(field: str) -> None:
    """缺任一目标版本或目标归属都必须拒绝，不能从当前最新值自动补齐。"""
    contracts = Contracts()
    request = v23_request()
    del request["context"]["goalContext"][field]
    with pytest.raises(ContractViolation):
        contracts.request(request)
    tool = v21_tool_request()
    del tool["goalFence"][field]
    with pytest.raises(ContractViolation):
        contracts.tool_request("search_stores", tool)


def test_old_versions_reject_goal_fields_and_business_catalog_is_unchanged() -> None:
    """旧版不能夹带新围栏，新工具信封必须逐字段复用原 17 项业务目录。"""
    contracts = Contracts()
    old_request = v22_request()
    old_request["context"]["goalContext"] = v23_request()["context"]["goalContext"]
    with pytest.raises(ContractViolation):
        contracts.request(old_request)
    old_tool = v20_tool_request()
    old_tool["goalFence"] = v21_tool_request()["goalFence"]
    with pytest.raises(ContractViolation):
        contracts.tool_request("search_stores", old_tool)
    assert contracts.tools_v21["tools"] == contracts.tools_v2["tools"] == contracts.tools["tools"]


def test_unknown_protocol_versions_are_rejected_without_latest_fallback() -> None:
    """运行和工具版本必须显式登记，不能用最新 Schema 接受拼错或未来版本。"""
    contracts = Contracts()
    request = v23_request()
    request["schemaVersion"] = "2.4"
    with pytest.raises(ContractViolation):
        contracts.request(request)
    tool = v21_tool_request()
    tool["schemaVersion"] = "2.2"
    with pytest.raises(ContractViolation):
        contracts.tool_request("search_stores", tool)


def test_goal_recovery_configuration_is_frozen_and_disabled_by_default() -> None:
    """GR-S28：冻结r1预算和默认关闭值，避免配置漂移扩大自动执行范围。"""
    settings = load_goal_settings()["goal_recovery"]
    assert settings == {
        "enabled": False,
        "read_retry_limit": 1,
        "retry_delay_ms": 200,
        "retry_after_max_ms": 2000,
        "automatic_recovery_deadline_ms": 10000,
        "residual_model_attempts": 1,
        "residual_model_timeout_ms": 25000,
        "recovery_request_deadline_ms": 60000,
        "max_recovery_rounds_per_goal": 3,
        "max_plan_nodes": 8,
        "public_read_ttl_seconds": 60,
        "owned_read_ttl_seconds": 15,
    }


def test_v23_execution_is_closed_until_goal_runtime_and_switch_are_enabled() -> None:
    """GR-S28：Schema可用不等于可执行；默认开关关闭时不得授权或降级到2.2。"""
    from service.app import create_app

    class ClosedEngine:
        """提供目标运行时形状，同时用断言证明默认门禁在授权前生效。"""

        goal_runtime = object()

        async def authorize(self, request) -> None:
            """门禁关闭时不应触达实际任务授权。"""
            raise AssertionError("默认关闭时不得进入目标任务授权")

    secret = "synthetic-goal-boundary-secret-32-characters"
    token = jwt.encode({"sub": "910001", "exp": int(time.time()) + 60}, secret, algorithm="HS256")
    with TestClient(create_app(engine=ClosedEngine(), internal_secret=secret)) as client:
        response = client.post(
            "/internal/v2/agent/runs",
            json=v23_request(),
            headers={"Authorization": "Bearer " + token},
        )
    assert response.status_code == 503
    assert response.json()["detail"] == "目标恢复执行链路尚未启用"
