"""新版内部协议回归：唯一标签和跨版本恢复约束，不能隐式兼容旧复合布尔。"""
import asyncio
import pytest
from fastapi import HTTPException
from service.contracts import Contracts, ContractViolation
from service.models import RunRequest
from service.engine import RunEngine


def request():
    """构造不含真实身份的新版合成请求，供接口及恢复校验复用。"""
    return RunRequest(schemaVersion="2.0", userId="user-test", sessionId="session-test", traceId="trace-test", runId="run-test", query="查订单和优惠券", context={})


def test_new_event_has_only_single_intent():
    """新版允许 composite，拒绝额外 isComposite，防止消费者继续依赖双输出。"""
    contracts = Contracts()
    event = dict(schemaVersion="2.0", eventId="event-test", eventType="intent_decided", traceId="trace-test", runId="run-test", sequence=1, status="running", payload={"intent":"composite"})
    contracts.event(event)
    event["payload"]["isComposite"] = True
    with pytest.raises(ContractViolation):
        contracts.event(event)


def test_new_service_refuses_old_checkpoint():
    """旧检查点没有新版标记，即使归属一致也不能交给新版重复规划或写入。"""
    class Store:
        """只模拟旧检查点读取，不执行工具或数据库副作用。"""
        def load(self, run_id):
            """返回旧版合成状态，预期授权校验拒绝恢复。"""
            return dict(userId="user-test", sessionId="session-test", intent="coupon", isComposite=False)
    engine = RunEngine(None, None, None, Store())
    with pytest.raises(HTTPException) as caught:
        asyncio.run(engine.authorize(request()))
    assert caught.value.status_code == 409
