"""AG07事件契约行为测试：观测只保留安全事实，不能把正文和任意标签带入日志。"""
import hashlib
import importlib
from pathlib import Path

import pytest


def api():
    """缺模块先报告指定断言；避免导入错误冒充有效红测。"""
    assert (Path(__file__).resolve().parents[1] / 'operations/events.py').exists(), '缺少AG07安全事件实现'
    return importlib.import_module('operations.events')


def test_whitelist_and_unknown_usage():
    """未知usage保留空，身份凭证与原正文不落盘。"""
    row = api().make_event('stage', {'service': 'agent', 'stage': 'tool.http', 'status': 'unknown',
                                    'password': '秘密哨兵', 'payload': {'user': '正文哨兵'}})
    assert row['schemaVersion'] == 'ag07.ops.v1'
    assert row['usage'] is None
    assert row['status'] == 'unknown'
    assert '哨兵' not in str(row)
    assert 'usage' in row['coverage']['missing']


def test_random_identity_hash_has_fixed_utf8_contract():
    """仅调用内部随机身份摘要接口；固定UTF8金标供跨语言一致性核对。"""
    value = '97d043b8-9aa2-46e6-9092-9f96b3ca856b'
    assert api().identity_key(value) == hashlib.sha256(value.encode('utf-8')).hexdigest()[:24]
    assert api().identity_key(None) is None


@pytest.mark.parametrize('field,value', [('stage', '用户正文'), ('durationMs', float('nan')),
                                        ('traceKey', '手机号原文'), ('toolName', '任意工具'),
                                        ('utcTime', '坏时钟'), ('modelId', 'https://key:secret')])
def test_untrusted_values_cannot_become_dynamic_labels(field, value):
    """白名单字段也不能接受任意正文；不将非法数值转为零耗时。"""
    with pytest.raises(ValueError):
        api().make_event('stage', {field: value})


def test_usage_is_copied_and_bool_is_not_token_count():
    """调用方后改字典不污染已入队事实，布尔/负数计数明确非法。"""
    usage = {'prompt_tokens': 2, 'completion_tokens': 1, 'total_tokens': 3, 'body': '正文'}
    row = api().make_event('model', {'usage': usage})
    usage['prompt_tokens'] = 99
    assert row['usage'] == {'prompt_tokens': 2, 'completion_tokens': 1, 'total_tokens': 3}
    with pytest.raises(ValueError):
        api().make_event('model', {'usage': {'prompt_tokens': True}})


def test_existing_recorder_emits_new_events_without_losing_legacy_or_error():
    """双输出相互隔离：旧sink坏掉仍给新sink，业务错误保持同一实例，不重做操作。"""
    from service import telemetry
    assert hasattr(telemetry, 'operations_scope'), '缺少应用所有权内的运维事件接线'
    rows = []

    class Receiver:
        """只收合成事件的内存接收器，不引入IO。"""
        def offer(self, row):
            """保存观测调用，用于检查次数和异常路径。"""
            rows.append(row)

    def broken_legacy(row):
        """模拟原诊断输出不可写，不影响新版本输出或业务。"""
        raise OSError('旧日志失败')

    recorder = telemetry.Recorder(sink=broken_legacy, clock=iter([0, 2_000_000]).__next__)
    original = RuntimeError('原业务异常')
    with telemetry.operations_scope({'sink': Receiver(), 'fields': {'service': 'agent'}}):
        with pytest.raises(RuntimeError) as captured:
            with recorder.span('tool.http', trace_key='97d043b8-9aa2-46e6-9092-9f96b3ca856b'):
                raise original
    assert captured.value is original
    assert len(rows) == 1
    assert rows[0]['status'] == 'error' and rows[0]['durationMs'] == 2.0


def test_new_scope_does_not_enable_other_application_or_legacy_sink():
    """请求作用域退出后不继续收其他应用事件；未开启旧文件时新输出仍可用。"""
    from service import telemetry
    assert hasattr(telemetry, 'operations_scope'), '缺少应用所有权内的运维事件接线'
    rows = []
    class Receiver:
        """内存观测器只用于验证作用域。"""
        def offer(self, row):
            """接收同请求的事件，不保存业务内容。"""
            rows.append(row)
    recorder = telemetry.Recorder(clock=iter([0, 1_000_000]).__next__)
    with telemetry.operations_scope({'sink': Receiver(), 'fields': {'service': 'agent'}}):
        with recorder.span('run.total'):
            pass
    with recorder.span('run.total'):
        pass
    assert len(rows) == 1


def test_event_type_limits_which_safe_fields_can_be_claimed():
    """合法字段也须符合事件类型；心跳不能伪称模型用量，工具事件不混入模型费用。"""
    fields = {'usage': {'prompt_tokens': 3}, 'modelId': 'decision', 'toolName': 'query_faq'}
    heartbeat = api().make_event('heartbeat', fields)
    tool = api().make_event('tool', fields)
    assert heartbeat['usage'] is None and heartbeat['toolName'] is None
    assert tool['usage'] is None and tool['modelId'] is None
    assert tool['toolName'] == 'query_faq'
