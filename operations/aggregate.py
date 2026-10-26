"""AG07有限窗口安全事件汇总；仅处理观察，不读取业务表或发起模型/工具动作。

事件去重与原执行键唯一提交分别计算。桶表示观测时长分布，不能作为AG06性能验收。
增量文件消费由独立读取器提供，本模块也限制单次输入以阻止无限历史重扫。
"""
from bisect import bisect_left
import json

from operations.events import make_event
from operations.pricing import usage_problem, utc_stamp


MAX_RECORDS = 32768
"""单窗口处理记录硬上限；超限明确报错，不能截尾后宣称完整。"""
BOUNDS = (0, 10, 50, 100, 500, 1000, 5000, 30000, 90000)
"""固定上闭时长桶，最后一个为正无穷；不提供虚假精确分位数。"""


def aggregate(records, window_start, window_end):
    """汇总左闭右开UTC窗口，返回计数/桶/缺口；坏事件、身份冲突或超限抛ValueError。

事件来源可信性由读入边界控制，本函数不能将任意自述receipt认证为权威业务事实。
返回的唯一提交是可信工具出口事件的聚合，不取代验收所需业务账本回读。
"""
    try:
        start, end = utc_stamp(window_start), utc_stamp(window_end)
        if start >= end:
            raise ValueError('invalid_window')
    except (ValueError, TypeError) as error:
        raise ValueError('invalid_window') from error
    requests = dict(accepted=0, rejected=0, completed=0, ok=0, error=0, cancelled=0, success_rate=None)
    tools = dict(attempted=0, committed_receipts=0, unique_committed=0, denied=0, unknown=0,
                 errors=0, missing_execution_identity=0)
    models = dict(logical_calls=0, errors=0, known_usage_calls=0, unknown_usage_calls=0, usage_coverage=None)
    result = {'status': 'no_data', 'window_start': window_start, 'window_end': window_end,
              'events': 0, 'duplicate_events': 0, 'outside_window': 0,
              'requests': requests, 'tools': tools, 'models': models,
              'transport': {'observable_sends': None, 'unknown_logical_calls': 0, 'coverage': 'unknown'},
              'histograms': {}, 'error_codes': {}, 'missing_duration': 0}
    seen, executions = {}, set()
    for index, raw in enumerate(records):
        # 输入预算计入重复与窗口外事件，不能用一串无关记录绕开读取上限。
        if index >= MAX_RECORDS:
            raise ValueError('record_budget_exceeded')
        if (not isinstance(raw, dict) or raw.get('schemaVersion') != 'ag07.ops.v1'
                or not raw.get('eventId') or not raw.get('utcTime')):
            raise ValueError('invalid_event_schema')
        row = make_event(raw.get('eventType'), raw)
        fingerprint = json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False)
        identity = row['eventId']
        if identity in seen:
            if seen[identity] != fingerprint:
                raise ValueError('event_identity_conflict')
            result['duplicate_events'] += 1
            continue
        seen[identity] = fingerprint
        if not start <= utc_stamp(row['utcTime']) < end:
            result['outside_window'] += 1
            continue
        result['events'] += 1
        kind, stage, status = row['eventType'], row['stage'], row['status']
        # 旧Recorder兼容模型阶段；一条记录只归一个类别，不能再按类型重复累加。
        is_send = kind == 'model' and status == 'attempted'
        is_model = kind == 'model' and not is_send or kind == 'stage' and (stage or '').startswith('model.')
        is_tool = kind == 'tool'
        # 真实准入在业务请求受理前输出admission/denied；它属于入口拒绝而不是工具失败。
        # 上方eventId去重已经完成，同一事件重读只计一次；不把任意tool/denied算成限流。
        if kind == 'admission' and status == 'denied':
            requests['rejected'] += 1
        if kind == 'request':
            if status in {'accepted', 'rejected'}:
                requests[status] += 1
            if status in {'ok', 'error', 'cancelled'}:
                requests['completed'] += 1
                requests[status] += 1
        if is_model:
            models['logical_calls'] += 1
            models['errors'] += status in {'error', 'cancelled'}
            known = usage_problem(row['usage']) is None
            models['known_usage_calls' if known else 'unknown_usage_calls'] += 1
            # 现有v1事件无HTTP发送凭据，不能从wrapper数量推导运输层发送次数。
            result['transport']['unknown_logical_calls'] += 1
        if is_send:
            # request hook证明调用到HTTP发送边界，不证明到达供应商或覆盖全部SDK重试。
            result['transport']['observable_sends'] = (result['transport']['observable_sends'] or 0) + 1
            result['transport']['coverage'] = 'partial'
        if is_tool:
            if status in {'attempted', 'denied', 'unknown'}:
                tools[status] += 1
            if status == 'error':
                tools['errors'] += 1
            if status == 'committed':
                tools['committed_receipts'] += 1
                if row['executionKeyHash']:
                    executions.add(row['executionKeyHash'])
                else:
                    tools['missing_execution_identity'] += 1
        # 桶按固定事件类型或阶段标签区分，追踪/任务身份不会成为无限基数标签。
        category = stage if kind == 'stage' and stage else kind
        if row['durationMs'] is not None:
            histogram = result['histograms'].setdefault(category,
                {'upper_bounds_ms': [*BOUNDS, '+Inf'], 'counts': [0] * (len(BOUNDS) + 1), 'samples': 0})
            histogram['counts'][bisect_left(BOUNDS, row['durationMs'])] += 1
            histogram['samples'] += 1
        else:
            result['missing_duration'] += 1
        if row['errorCode']:
            code = row['errorCode']
            result['error_codes'][code] = result['error_codes'].get(code, 0) + 1
    # 零分母不产生成功率；未知usage单列，唯一提交不按重复回执数量夸大。
    tools['unique_committed'] = len(executions)
    if requests['completed']:
        requests['success_rate'] = requests['ok'] / requests['completed']
    if models['logical_calls']:
        models['usage_coverage'] = models['known_usage_calls'] / models['logical_calls']
    if result['events']:
        result['status'] = 'observed'
    return result
