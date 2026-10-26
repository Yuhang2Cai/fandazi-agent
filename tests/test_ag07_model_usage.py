"""模型适配前usage采集的零网络验证；保留领域返回、原异常和单次调用分母。"""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import httpx

from intent.decision_model_adapter import DecisionModelAdapter, InvalidModelOutput
from intent.router_fallback_adapter import RouterFallbackAdapter
from intent.template_loader import load_intent_template
from service import telemetry


def test_decision_sdk_usage_captured_before_domain_conversion(monkeypatch):
    """真实SDK的usage属性使用input/output_tokens；领域ModelDecision保持原结构。"""
    records = []; calls = []
    monkeypatch.setattr(telemetry, 'recorder', telemetry.Recorder(sink=records.append))
    answer = SimpleNamespace(choice='coupon', confidence=.9, probabilities={'coupon': .9})
    sdk = SimpleNamespace(choices={'intent': answer}, usage=SimpleNamespace(input_tokens=120, output_tokens=12))
    def invoke(**request):
        """合成一次SDK响应，绝不创建网络客户端。"""
        calls.append(request); return sdk
    template = load_intent_template(Path(__file__).resolve().parents[1] / 'config/intent_templates.yaml')
    result = telemetry.traced_invoke('model.decision', DecisionModelAdapter(SimpleNamespace(system_one=invoke), template).classify, '查优惠券')
    assert result.intent == 'coupon' and not hasattr(result, 'usage')
    assert len(calls) == 1 and len(records) == 1
    assert records[0]['usage'] == {'prompt_tokens': 120, 'completion_tokens': 12}
    assert records[0]['counters']['model_calls'] == 1
    # 业务无效答案仍消耗这一次SDK响应，不能因解析失败丢掉usage。
    answer.choice = '非法标签'
    with pytest.raises(InvalidModelOutput):
        telemetry.traced_invoke('model.decision', DecisionModelAdapter(SimpleNamespace(system_one=invoke), template).classify, '合成输入')
    assert records[-1]['status'] == 'error' and records[-1]['usage']['prompt_tokens'] == 120


def test_fallback_usage_and_cached_tokens_survive_conversion(monkeypatch):
    """重模型JSON转换同样保留usage，缓存字段仅从供应商明确统计提取。"""
    records = []
    monkeypatch.setattr(telemetry, 'recorder', telemetry.Recorder(sink=records.append))
    response = SimpleNamespace(content=json.dumps({'intent': 'coupon', 'confidence': .9, 'scores': {'coupon': .9}}),
        usage_metadata={'input_tokens': 10, 'output_tokens': 2, 'total_tokens': 12,
                        'input_token_details': {'cache_read': 4}})
    template = load_intent_template(Path(__file__).resolve().parents[1] / 'config/intent_templates.yaml')
    adapter = RouterFallbackAdapter(SimpleNamespace(invoke=lambda request: response), template)
    assert telemetry.traced_invoke('model.fallback', adapter.classify, '合成输入').intent == 'coupon'
    assert records[0]['usage'] == {'prompt_tokens': 10, 'completion_tokens': 2, 'total_tokens': 12, 'cached_tokens': 4}


def test_capture_scope_isolated_and_reset_after_exception(monkeypatch):
    """并发转换不能串usage，退出或失败后没有下一请求遗留上下文。"""
    assert hasattr(telemetry, 'capture_model_usage'), '缺少领域转换前usage采集入口'
    records = []
    monkeypatch.setattr(telemetry, 'recorder', telemetry.Recorder(sink=records.append))
    async def converted(number):
        """交错并发模拟先采集后转换，返回结果故意不携带usage。"""
        telemetry.capture_model_usage({'usage': {'prompt_tokens': number, 'completion_tokens': 1}})
        await asyncio.sleep(0)
        return number
    async def run():
        """两个跨度共享接收器，采集上下文必须独立。"""
        return await asyncio.gather(*(telemetry.traced_ainvoke('model.task', converted, n) for n in (3, 7)))
    assert asyncio.run(run()) == [3, 7]
    assert sorted(row['usage']['prompt_tokens'] for row in records) == [3, 7]
    telemetry.capture_model_usage({'usage': {'prompt_tokens': 999, 'completion_tokens': 1}})
    telemetry.traced_invoke('model.task', lambda: object())
    assert records[-1]['usage'] is None


def test_http_hooks_count_observed_attempts_without_recounting_logical_call(monkeypatch):
    """HTTP回调可见三次发送但只有一次逻辑调用；不能据此宣称其他SDK隐藏发送已覆盖。"""
    assert hasattr(telemetry, 'model_request_hook'), '缺少模型HTTP发送观测入口'
    from operations.aggregate import aggregate
    rows = []
    class Receiver:
        """合成内存接收器，无文件/网络副作用。"""
        def offer(self, row):
            """保存严格事件以核对分母。"""
            rows.append(row)
    monkeypatch.setattr(telemetry, 'recorder', telemetry.Recorder())
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200)),
                      event_hooks={'request': [telemetry.model_request_hook]}) as client:
        def operation():
            """显式三次合成HTTP，模拟SDK重试可见性，不在生产增加重试。"""
            for _ in range(3): client.post('https://model.invalid', json={'private': '正文哨兵'})
            return {'usage': {'prompt_tokens': 2, 'completion_tokens': 1}}
        with telemetry.operations_scope({'fields': {'service': 'agent'}, 'sink': Receiver()}):
            telemetry.traced_invoke('model.task', operation)
    assert len(rows) == 4 and '正文哨兵' not in str(rows)
    result = aggregate(rows, '2026-01-01T00:00:00+00:00', '2099-01-01T00:00:00+00:00')
    assert result['models']['logical_calls'] == 1
    assert result['transport']['observable_sends'] == 3
    assert result['transport']['coverage'] == 'partial'


def test_owned_async_transport_installs_hooks_without_changing_response(monkeypatch):
    """真实HTTPX客户端配合合成transport验证生产池接线，usage和业务返回不变。"""
    from service.providers import TaskModelTransport
    original = httpx.AsyncClient; options = []; sends = []
    def factory(**kwargs):
        """仅替换底层网络，保留实际客户端回调和生命周期。"""
        options.append(kwargs)
        kwargs['transport'] = httpx.MockTransport(lambda request: (sends.append(request), httpx.Response(200, json={'usage': {'total_tokens': 3}}))[1])
        return original(**kwargs)
    monkeypatch.setattr(httpx, 'AsyncClient', factory)
    async def run():
        """单次调用后关闭自己持有的池。"""
        transport = TaskModelTransport()
        try:
            return await transport.response({'model': 'synthetic'}, 'https://model.invalid', 'synthetic')
        finally:
            await transport.aclose()
    assert asyncio.run(run()) == {'usage': {'total_tokens': 3}}
    assert len(sends) == 1 and options[0].get('event_hooks', {}).get('request'), '任务模型池未接HTTP观测'


def test_openai_nested_cache_and_invalid_usage_not_partial(monkeypatch):
    """原生JSON的缓存细节可提取；非法关键计数不能被删除后变成貌似完整usage。"""
    records = []
    monkeypatch.setattr(telemetry, 'recorder', telemetry.Recorder(sink=records.append))
    response = {'usage': {'prompt_tokens': 10, 'completion_tokens': 2,
                          'prompt_tokens_details': {'cached_tokens': 3}}}
    assert telemetry.traced_invoke('model.task', lambda: response) is response
    assert records[-1]['usage']['cached_tokens'] == 3
    response['usage']['completion_tokens'] = True
    telemetry.traced_invoke('model.task', lambda: response)
    assert records[-1]['usage'] is None


def test_root_request_links_usage_and_records_accepted_before_completion(monkeypatch):
    """输入尚无业务run时保留request关联，模型阶段继承；根请求接收与终态不能混计。"""
    from operations.events import identity_key
    rows = []
    class Receiver:
        """内存保存安全事件，业务体可观察请求已经开始。"""
        def offer(self, row):
            """保存事件用于核因果顺序。"""
            rows.append(row); return True
    monkeypatch.setattr(telemetry, 'recorder', telemetry.Recorder())
    @telemetry.observed('input.total', trace_argument='payload')
    async def work(payload):
        """模拟已鉴权输入入口，调用模型替身且不分配业务run。"""
        assert any(row['eventType'] == 'request' and row['status'] == 'accepted' for row in rows)
        async def model():
            """合成返回不发HTTP。"""
            return {'usage': {'prompt_tokens': 1, 'completion_tokens': 1}}
        return await telemetry.traced_ainvoke('model.task', model)
    with telemetry.operations_scope({'fields': {'service': 'agent'}, 'sink': Receiver()}):
        asyncio.run(work(SimpleNamespace(requestId='request-internal-a')))
    requests = [row for row in rows if row['eventType'] == 'request']
    assert [row['status'] for row in requests] == ['accepted', 'ok']
    assert requests[0]['spanId'] == requests[1]['spanId']
    child = next(row for row in rows if row.get('stage') == 'model.task')
    assert child['requestKey'] == identity_key('request-internal-a') and child['runKey'] is None
    assert child['modelId'] == 'task'
