"""实际模型传输计量器的边界测试：只测实验白名单端点，不把预算估计或重试隐藏为零。"""
import asyncio
import importlib
import json
from pathlib import Path
import httpx
import pytest


def test_transport_cause_codes_are_observed_without_secret_text(metrics_api, tmp_path):
    """仅异常类型不足以区分本机资源和外部连接问题；保存数值原因码但禁止保存异常正文。"""
    import time
    output=tmp_path/'cause.jsonl'
    recorder=metrics_api.ModelMetrics(output,{'model.example'})
    request=httpx.Request('POST','https://model.example/chat/completions',
        json={'model':'qwen-plus','messages':[{'content':'私有提示词'}]},headers={'Authorization':'synthetic-secret'})
    native=OSError(10055,'私有底层错误正文')
    native.winerror=10055
    error=httpx.ConnectError('私有连接错误正文',request=request)
    error.__cause__=native
    recorder.record(request,None,time.perf_counter(),error)
    raw=output.read_text(encoding='utf-8');row=json.loads(raw)
    assert row.get('error_chain')==[
        {'type':'ConnectError','errno':None,'winerror':None},
        {'type':'OSError','errno':10055,'winerror':10055}], '必须保留安全的底层连接原因码'
    assert all(value not in raw for value in ('私有提示词','synthetic-secret','私有底层错误正文','私有连接错误正文'))


@pytest.fixture
def metrics_api():
    """实现缺失以明确断言失败，防止把导入异常当作预期红测通过。"""
    assert Path(__file__).with_name('context_model_metrics.py').is_file(), '缺少实际模型HTTP计量器'
    return importlib.import_module('tests.context_model_metrics')


@pytest.mark.parametrize('usage,expected', [
    ({'prompt_tokens': 12, 'completion_tokens': 3}, (12, 3)),
    ({'input_tokens': 8, 'output_tokens': 2}, (8, 2)),
    ({}, (None, None)),
])
def test_real_response_usage_is_kept_and_absence_is_not_zero(metrics_api, tmp_path, usage, expected):
    """兼容实际Qwen/OpenAI和TypeSafe字段；缺失用None，不能声称零token。"""
    output = tmp_path / 'usage.jsonl'
    recorder = metrics_api.ModelMetrics(output, {'model.example'})
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={'usage': usage}))
    with recorder.install(), recorder.scope(user='synthetic', session='session', run='run', trace='trace'):
        with httpx.Client(transport=transport) as client:
            result = client.post('https://model.example/chat/completions', json={'model': 'qwen-plus', 'messages': [{'content': '秘密原文'}]})
            assert result.status_code == 200
    row = json.loads(output.read_text(encoding='utf-8'))
    assert (row['input_tokens'], row['output_tokens']) == expected
    assert row['run'] == 'run' and row['status'] == 200 and row['elapsed_ms'] >= 0
    assert '秘密原文' not in output.read_text(encoding='utf-8')


def test_retries_and_transport_error_are_separate_real_attempts(metrics_api, tmp_path):
    """三次send包括503、网络异常及成功必须逐次记录，不把SDK调用次数当HTTP次数。"""
    output = tmp_path / 'retry.jsonl'
    recorder = metrics_api.ModelMetrics(output, {'model.example'})
    attempt = 0
    def send(request):
        """只在测试边界制造结果，验证计量器不改变客户端自己的重试策略。"""
        nonlocal attempt
        attempt += 1
        if attempt == 1: return httpx.Response(503, json={})
        if attempt == 2: raise httpx.ConnectError('敏感连接信息', request=request)
        return httpx.Response(200, json={'usage': {'prompt_tokens': 4, 'completion_tokens': 1}})
    with recorder.install(), recorder.scope(user='synthetic', session='session', run='run', trace='trace'):
        with httpx.Client(transport=httpx.MockTransport(send)) as client:
            for _ in range(3):
                try: client.post('https://model.example/chat/completions', json={'model': 'qwen-plus'})
                except httpx.ConnectError: pass
    rows = [json.loads(line) for line in output.read_text(encoding='utf-8').splitlines()]
    assert len(rows) == 3 and [row['status'] for row in rows] == [503, None, 200]
    assert rows[1]['error'] == 'ConnectError'
    assert '敏感连接信息' not in output.read_text(encoding='utf-8')


def test_async_and_thread_scope_and_business_exclusion(metrics_api, tmp_path):
    """异步请求及to_thread继承同一运行身份；实际业务端点不写模型统计。"""
    output = tmp_path / 'async.jsonl'
    recorder = metrics_api.ModelMetrics(output, {'model.example'})
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={'usage': {'input_tokens': 2, 'output_tokens': 1}}))
    async def run():
        """混合异步/线程调用用于模拟真实解释器和同步分类SDK的路径。"""
        with recorder.install(), recorder.scope(user='synthetic', session='session', run='run', trace='trace'):
            async with httpx.AsyncClient(transport=transport) as client:
                await client.post('https://model.example/chat/completions', json={'model': 'qwen-plus'})
                await client.post('http://127.0.0.1:8083/tools/get_store_detail', json={})
            def sync():
                """线程内直接使用真实客户端类型，验证contextvars传播。"""
                with httpx.Client(transport=transport) as client:
                    client.post('https://model.example/system_one', json={'model': 'decision-model-preview'})
            await asyncio.to_thread(sync)
    asyncio.run(run())
    rows = [json.loads(line) for line in output.read_text(encoding='utf-8').splitlines()]
    assert len(rows) == 2 and all(row['trace'] == 'trace' for row in rows)


def test_typesafe_httpx2_usage_and_restoration(metrics_api, tmp_path):
    """TypeSafe实际使用httpx2，单独覆盖它；退出实验装饰后还原原send。"""
    import httpx2
    original = httpx2.Client.send
    output = tmp_path / 'sdk.jsonl'
    recorder = metrics_api.ModelMetrics(output, {'model.example'})
    with recorder.install():
        with httpx2.Client(transport=httpx2.MockTransport(lambda request: httpx2.Response(200, json={'usage': {'input_tokens': 7, 'output_tokens': 2}}))) as client:
            client.post('https://model.example/system_one', json={'model': 'decision-model-preview'})
    assert httpx2.Client.send is original
    row = json.loads(output.read_text(encoding='utf-8'))
    assert row['input_tokens'] == 7 and row['run'] is None and row['background'] is True


def test_truncated_model_response_preserves_original_network_failure(metrics_api, tmp_path):
    """响应体截断仍抛原ReadError；证据读取不能用ResponseNotRead覆盖真实失败原因。"""
    class BrokenBody(httpx.SyncByteStream):
        """模拟网络已返回头部、正文随后读取失败的实际边界。"""
        def __iter__(self):
            """正文不完整时抛传输异常，不提供可伪造的usage。"""
            raise httpx.ReadError('正文截断')
            yield b''
    output=tmp_path/'truncated.jsonl'
    recorder=metrics_api.ModelMetrics(output,{'model.example'})
    with recorder.install():
        with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,stream=BrokenBody()))) as client:
            with pytest.raises(httpx.ReadError):
                request=client.build_request('POST','https://model.example/chat/completions',json={'model':'qwen-plus'})
                client.send(request,stream=True)
    row=json.loads(output.read_text(encoding='utf-8'))
    assert row['error']=='ReadError' and row['input_tokens'] is None
