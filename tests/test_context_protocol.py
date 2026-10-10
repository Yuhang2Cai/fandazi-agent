"""CC-01 版本边界测试：独立固定新字段、旧版拒绝及跨版本恢复预期。"""

import asyncio
import copy
import json
import time

import jwt
import pytest
from fastapi import HTTPException
from service.contracts import Contracts, ContractViolation
from service.models import RunRequest
from service.engine import RunEngine
from tests.test_agent_service_api import build


def request(version="2.1"):
    """构造合成可信来源，不使用真实用户、凭证或数据库标识。"""
    return dict(schemaVersion=version, userId="42", sessionId="synthetic-session", traceId="trace-1",
                runId="synthetic-run", query="你好", context={"conversationSource": {
                    "sourceMessageId": "source-1", "conversationEpoch": "epoch-1", "turnSequence": 1,
                    "historyRecorded": True}})


def test_new_context_contract_is_separate_and_old_request_remains_strict():
    """同一字段只在 2.1 合法，不能通过扩大旧 2.0 的 Schema 偷渡新能力。"""
    contracts = Contracts()
    contracts.request(request())
    with pytest.raises(ContractViolation):
        contracts.request(request("2.0"))
    old = request("2.0")
    old["context"] = {}
    contracts.request(old)


@pytest.mark.parametrize("field,value", [("turnSequence", 0), ("turnSequence", True),
                                         ("sourceMessageId", ""), ("conversationEpoch", ""),
                                         ("historyRecorded", "true"), ("confirmationAccepted", True)])
def test_source_fields_are_typed_and_cannot_carry_authority(field, value):
    """顺序和出处不可缺省或夹带授权；拒绝布尔伪装序号以及任意扩展字段。"""
    raw = request()
    raw["context"]["conversationSource"][field] = value
    with pytest.raises(ContractViolation):
        Contracts().request(raw)


def test_selection_contains_only_registered_reference_and_positive_ordinal():
    """选择引用不得传任意对象数组，列表版本及序数必须有下界。"""
    raw = request()
    raw["context"]["selectionRef"] = {"presentationId": "p-1", "version": 1, "ordinal": 2}
    # 关联整份列表不代表用户已经选择某项；省略序号必须合法，明确选择仍严格使用正整数。
    associated=copy.deepcopy(raw)
    associated["context"]["selectionRef"].pop("ordinal")
    Contracts().request(associated)
    Contracts().request(raw)
    for change in ({"ordinal": 0}, {"version": 0}, {"orderedIds": ["other-user-resource"]}):
        invalid = copy.deepcopy(raw)
        invalid["context"]["selectionRef"].update(change)
        with pytest.raises(ContractViolation):
            Contracts().request(invalid)


def test_real_http_and_ndjson_echo_validated_request_version():
    """通过真实 FastAPI HTTP 边界验证版本；工具替身只证明本测试没有业务调用。"""
    client, secret, _, tools, _ = build("greeting")
    token = jwt.encode({"sub": "42", "exp": int(time.time()) + 60}, secret, algorithm="HS256")
    response = client.post("/internal/v2/agent/runs", json=request(), headers={"Authorization": "Bearer " + token})
    assert response.status_code == 200
    rows = [json.loads(line) for line in response.text.splitlines()]
    assert rows and all(row["schemaVersion"] == "2.1" for row in rows)
    assert rows[-1]["eventType"] == "run_completed"
    assert not tools.calls


def test_old_active_run_cannot_silently_change_context_protocol():
    """意图协议均为 2.0 也不能把旧活动 run 静默迁到上下文 2.1。"""
    class Store:
        """旧检查点没有 contextProtocolVersion，按原 2.0 恢复。"""
        def load(self, run_id):
            """返回同归属但等待中的 B2 检查点，隔离版本判断。"""
            return dict(userId="42", sessionId="synthetic-session", intentSchemaVersion="2.0", status="waiting_input")
    with pytest.raises(HTTPException) as caught:
        asyncio.run(RunEngine(None, None, None, Store()).authorize(RunRequest.model_validate(request())))
    assert caught.value.status_code == 409
