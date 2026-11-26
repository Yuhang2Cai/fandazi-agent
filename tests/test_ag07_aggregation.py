"""AG07窗口汇总测试：执行尝试、唯一提交、逻辑模型调用各有分母，不冒称性能通过。"""
from copy import deepcopy
import importlib
from pathlib import Path
import uuid

import pytest
from operations.events import make_event


START = '2026-10-27T00:00:00+00:00'
END = '2026-10-27T00:01:00+00:00'
"""窗口左闭右开，避免相邻窗口把边界事件算两次。"""


def aggregator():
    """明确缺失模块的预期断言，不让收集失败替代业务红测。"""
    assert (Path(__file__).resolve().parents[1] / 'operations/aggregate.py').exists(), '缺少AG07汇总实现'
    return importlib.import_module('operations.aggregate')


def event(kind, **fields):
    """仅构造合成安全事件；原始业务对象与账号不进入夹具。"""
    return make_event(kind, {'service': 'agent', 'instanceId': uuid.uuid4().hex,
                             'utcTime': START, 'status': 'ok', **fields})


def test_no_samples_not_success_or_zero_cost():
    """零分母展示no_data，不输出100%或伪零费用。"""
    result = aggregator().aggregate([], START, END)
    assert result['status'] == 'no_data' and result['events'] == 0
    assert result['requests']['success_rate'] is None
    assert result['models']['usage_coverage'] is None
    assert result['transport']['observable_sends'] is None


def test_real_admission_events_feed_rejection_alert_without_tool_denials():
    """生产双服务输出admission/denied；三次拒绝应触发A04，业务工具拒绝不计限流。"""
    from operations.alerts import AlertEngine
    rows=[event('admission',status='denied',service=service) for service in ('spring','agent','spring')]
    rows += [deepcopy(rows[0]),event('tool',status='denied')]
    result=aggregator().aggregate(rows,START,END)
    assert result['requests']['rejected']==3
    assert result['requests']['completed']==0 and result['tools']['denied']==1
    notices=AlertEngine().evaluate({'rejected':result['requests']['rejected']},1)
    assert any(row['rule']=='A04' and row['reason']=='admission_rejected' for row in notices)


def test_event_dedup_and_separate_unique_execution():
    """同事件读两次只计一次；两次同键回执为两次观察，但唯一业务提交仅一。"""
    first = event('tool', status='committed', toolName='create_group_buy_order', executionKeyHash='a'*24)
    replay = event('tool', status='committed', toolName='create_group_buy_order', executionKeyHash='a'*24)
    result = aggregator().aggregate([first, deepcopy(first), replay], START, END)
    assert result['events'] == 2 and result['duplicate_events'] == 1
    assert result['tools']['committed_receipts'] == 2 and result['tools']['unique_committed'] == 1


def test_event_id_conflict_rejected_not_pick_winning_row():
    """相同eventId不同事实不可择优去重，必须暴露证据冲突。"""
    first = event('tool', status='unknown')
    altered = deepcopy(first); altered['status'] = 'committed'
    with pytest.raises(ValueError, match='event_identity_conflict'):
        aggregator().aggregate([first, altered], START, END)


def test_request_status_denominator_and_histogram_edges():
    """accept不是完成；固定桶使用上闭界，只给直方图不捏造精确P95。"""
    rows = [event('request', status=status, durationMs=duration)
            for status, duration in [('accepted', 0), ('ok', 10), ('error', 11),
                                     ('cancelled', 90001), ('rejected', 5)]]
    result = aggregator().aggregate(rows, START, END)
    assert result['requests'] == {'accepted': 1, 'rejected': 1, 'completed': 3,
                                  'ok': 1, 'error': 1, 'cancelled': 1, 'success_rate': 1/3}
    assert result['histograms']['request']['counts'] == [1, 2, 1, 0, 0, 0, 0, 0, 0, 1]
    assert 'p95' not in result['histograms']['request']


def test_unknown_usage_and_failed_models_preserve_denominators():
    """模型异常同样是逻辑调用，stage兼容只计一次；wrapper不能冒称实际发送。"""
    rows = [event('stage', stage='model.task', usage={'prompt_tokens': 2, 'completion_tokens': 1}),
            event('model', modelId='decision', status='error'),
            event('stage', stage='route.local')]
    result = aggregator().aggregate(rows, START, END)
    assert result['models']['logical_calls'] == 2
    assert result['models']['known_usage_calls'] == 1 and result['models']['unknown_usage_calls'] == 1
    assert result['models']['errors'] == 1 and result['models']['usage_coverage'] == .5
    assert result['transport']['unknown_logical_calls'] == 2


def test_window_and_schema_fail_closed():
    """跨窗口事件不混算，错误schema与倒置窗口不能冒充零样本。"""
    outside = event('request', utcTime=END)
    assert aggregator().aggregate([outside], START, END)['events'] == 0
    bad = event('request'); bad['schemaVersion'] = 'old.v0'
    with pytest.raises(ValueError, match='invalid_event_schema'):
        aggregator().aggregate([bad], START, END)
    with pytest.raises(ValueError, match='invalid_window'):
        aggregator().aggregate([], END, START)


def test_unknown_write_and_missing_execution_identity_stay_visible():
    """未知写不可并入成功；缺执行键的提交声明不能进入唯一提交分母。"""
    result = aggregator().aggregate([event('tool', status='unknown'),
        event('tool', status='denied'), event('tool', status='attempted'),
        event('tool', status='committed')], START, END)
    assert result['tools']['unknown'] == 1 and result['tools']['denied'] == 1
    assert result['tools']['attempted'] == 1 and result['tools']['unique_committed'] == 0
    assert result['tools']['missing_execution_identity'] == 1


def test_bounded_input_does_not_silently_drop_tail():
    """离线API也须有记录上限，超限明确拒绝而不是截取前缀后报告完整。"""
    api = aggregator()
    one = event('heartbeat')
    with pytest.raises(ValueError, match='record_budget_exceeded'):
        api.aggregate((one for _ in range(api.MAX_RECORDS + 1)), START, END)
