"""AG06全采集窗口隔离证据的离线协议守卫；不实现或启用内核事件观察源。

事件必须由未来受信来源证明覆盖所有相关成功映射变更、继承、文件内容及命名空间。
来源摘要、序号和零丢失字段在此仅核对协议一致性，不能自行证明内核事件未遗漏。
因此所有通过结果均保留kernel_source_verified=False、isolation_authorized=False；
缺少真实生产者及其覆盖验证时，严禁把本模块作为自动部署或业务准入入口。
"""
import hashlib
import json

from .proc_isolation import _file_identity, _integer, _require, validate_inventory

# 四类观察缺一不可；只有fork/exit或系统调用进入日志不等于成功映射变化全覆盖。
CHANNELS = ('lifecycle', 'mapping', 'file_integrity', 'namespace')


def _check_event(name, event, binding):
    """检查窗口内每条变化，不裁掉开始前或停止后的已观察异常，也不以末态覆盖历史。"""
    kind, target, target_file = event.get('kind'), binding['target_pid'], binding['target_file']
    if name == 'lifecycle':
        _require(kind in ('fork', 'exec', 'exit'), 'unknown_event')
        _require(_integer(event.get('pid'), 1) and _integer(event.get('start_ticks'), 1), 'event_identity')
        # 目标进程自身变化全部拒绝；外部进程须有来源提供的确证，缺字段不默认未映射。
        _require(event['pid'] != target and event.get('target_mapped') is False, 'target_lifecycle_changed')
        if kind == 'fork':
            _require(_integer(event.get('parent_pid'), 1) and event['parent_pid'] != target,
                     'target_lifecycle_changed')
    elif name == 'mapping':
        _require(kind in ('map', 'unmap', 'remap'), 'unknown_event')
        _require(_integer(event.get('pid'), 1) and _integer(event.get('start_ticks'), 1)
                 and _file_identity(event.get('file')), 'event_identity')
        # 任何目标文件映射变化均破坏本轮固定条件；短暂共享后unmap也不能消除前条失败。
        _require(event['file'] != target_file, 'target_mapping_changed')
    elif name == 'file_integrity':
        _require(kind in ('write', 'replace', 'unlink'), 'unknown_event')
        _require(_file_identity(event.get('file')), 'event_identity')
        _require(event['file'] != target_file, 'target_file_changed')
    else:
        # 此通道只发布相关根视图/目标命名空间的改变；不能通过自报unrelated忽略变化。
        _require(kind in ('mount_change', 'namespace_change'), 'unknown_event')
        raise ValueError('namespace_changed')


def validate_window(ledger, evidence, expected):
    """验证离线全窗协议与独立冻结预期；返回有限结论或ValueError，无I/O副作用。

expected由冻结输入提供，不能从evidence自身复制生成。初始账本严格先验，四通道
每条事件都检查，任何缺口直接失败。真实模式当前明确不支持，禁止将合成数据放行。
"""
    validate_inventory(ledger)
    _require(type(evidence) is dict and evidence.get('mode') == 'offline_contract', 'offline_mode_only')
    _require(type(expected) is dict and type(expected.get('binding')) is dict, 'expected_binding')
    binding = evidence.get('binding')
    _require(type(binding) is dict and binding == expected['binding'], 'binding')
    # 证据绑定对象及原始账本全文，避免给完整旧账本搭配本轮不完整记录。
    required = ('run_id', 'root_namespace', 'clock_id', 'elf_sha256', 'inventory_sha256')
    _require(all(type(binding.get(key)) is str and binding[key] for key in required), 'binding')
    _require(binding['root_namespace'] == 'pid:[4026531836]'
             and binding['clock_id'] == 'single-kernel-monotonic', 'binding')
    _require(type(binding.get('target_pid')) is int and binding['target_pid'] == ledger['target_pid']
             and _file_identity(binding.get('target_file'))
             and binding['target_file'] == ledger['target_file'], 'binding')
    target_row = next(row for row in ledger['rows'] if row['pid'] == ledger['target_pid'])
    _require(type(binding.get('target_start_ticks')) is int
             and binding['target_start_ticks'] == target_row['before']['start_ticks'], 'binding')
    digest = hashlib.sha256(json.dumps(ledger, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    _require(binding['inventory_sha256'] == digest, 'inventory_binding')

    # 单一单调时钟上的扫描与探针时段必须有序，并被每个通道完整包围。
    times = [evidence.get(key) for key in ('scan_start_ns', 'scan_end_ns', 'probe_on_ns', 'probe_off_ns')]
    _require(all(_integer(value, 0) for value in times), 'window_time')
    scan_start, scan_end, probe_on, probe_off = times
    _require(scan_start <= scan_end <= probe_on < probe_off, 'window_time')
    sources = expected.get('source_versions')
    _require(type(sources) is dict and set(sources) == set(CHANNELS)
             and all(type(value) is str and len(value) == 64 for value in sources.values()), 'source_contract')
    streams = evidence.get('streams')
    _require(type(streams) is list and len(streams) == len(CHANNELS)
             and all(type(stream) is dict for stream in streams), 'channels')
    _require(sorted(stream.get('name', '') for stream in streams) == sorted(CHANNELS), 'channels')
    counts = {}
    for stream in streams:
        name = stream['name']
        _require(stream.get('source_version') == sources[name], 'source_version')
        _require(all(type(stream.get(key)) is int and stream[key] == 0
                     for key in ('lost_events', 'lost_buffers')), 'observation_loss')
        events = stream.get('events')
        _require(type(events) is list and len(events) >= 2
                 and all(type(event) is dict for event in events), 'event_stream')
        _require(events[0].get('kind') == 'begin' and events[-1].get('kind') == 'end', 'stream_boundary')
        previous = -1
        for seq, event in enumerate(events):
            _require(type(event.get('seq')) is int and event['seq'] == seq, 'sequence_gap')
            _require(_integer(event.get('ns'), 0) and event['ns'] >= previous, 'event_time')
            previous = event['ns']
            if 0 < seq < len(events) - 1:
                _check_event(name, event, binding)
        _require(events[0]['ns'] <= scan_start and events[-1]['ns'] >= probe_off, 'coverage_gap')
        counts[name] = len(events)

    # 不提供“来源已证实”的可配置开关，避免离线测试或自报元数据意外解锁真实采集。
    return {'offline_contract_complete': True, 'channel_events': counts,
            'kernel_source_verified': False, 'isolation_authorized': False}
