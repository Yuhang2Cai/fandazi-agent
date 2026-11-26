"""工具观测覆盖HTTP后的解析/业务校验，普通成功响应不能冒称唯一提交已回查。"""
import asyncio
import httpx
import pytest

from service import telemetry
from service.models import ToolFailure
from tests.test_spring_tool_client import build_client, run_request, success, tool_case


@pytest.mark.parametrize('mode,expected', [('valid', 'ok'), ('malformed', 'unknown'),
                                         ('lost', 'unknown'), ('denied', 'denied')])
def test_full_tool_span_and_safe_outcome(monkeypatch, mode, expected):
    """四类真实客户端边界以合成transport运行，写响应不明必须unknown且实际发送只有一。"""
    rows, legacy = [], []
    class Receiver:
        """只记录安全事件，禁止原payload和凭据进入公开观测。"""
        def offer(self, row):
            """追加事件后返回成功，模拟无故障sink。"""
            rows.append(row); return True
    payload, data = tool_case('create_group_buy_order')
    def handler(request):
        """只替换网络结果，其余生产JWT、Schema和解析路径均实际执行。"""
        if mode == 'lost': raise httpx.ReadError('合成丢响应', request=request)
        if mode == 'malformed': return success({'wrong': 'private-body-sentinel'})
        if mode == 'denied': return httpx.Response(403, json={'schemaVersion': '1.1', 'ok': False,
            'data': {}, 'error': {'code': 'FORBIDDEN', 'message': '合成拒绝', 'retryable': False}})
        return success(data)
    client, _, calls = build_client(handler)
    monkeypatch.setattr(telemetry.recorder, 'sink', legacy.append)
    async def run():
        """按每次调用拥有的真实客户端关闭，防止测试残留连接。"""
        try:
            return await client.invoke('create_group_buy_order', payload, run_request(), 'isolated-task')
        finally:
            await client.aclose()
    with telemetry.operations_scope({'fields': {'service': 'agent'}, 'sink': Receiver()}):
        if mode == 'valid': assert asyncio.run(run()) == data
        else:
            with pytest.raises(ToolFailure) as captured: asyncio.run(run())
            assert captured.value.uncertain == (mode in {'lost', 'malformed'})
    assert len(calls) == 1
    assert len(legacy) == 1 and legacy[0]['status'] == ('ok' if mode == 'valid' else 'error')
    outcomes = [row for row in rows if row['eventType'] == 'tool']
    assert [row['status'] for row in outcomes] == ['attempted', expected]
    assert outcomes[0]['executionKeyHash'] == outcomes[1]['executionKeyHash']
    assert outcomes[1]['runKey'] is not None and outcomes[1]['taskKey'] is not None
    assert 'private-body-sentinel' not in str(rows) and 'isolated-user' not in str(rows)
    assert all(row['status'] != 'committed' for row in outcomes)
