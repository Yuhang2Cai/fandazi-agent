"""AG06逐进程扫描证据的离线驱动和守卫，无业务、容器或探针启动能力。

读取边界由调用方注入。本模块不提供Linux适配器，不能把合成输入通过解释成真实隔离。
未来适配器必须绑定真实proc目录句柄，并通过同一句柄相对读取身份和maps；重新拼接
数字PID路径、由布尔标志宣称退出、或只有汇总计数的旧记录均不满足证明协议。
即使扫描账本闭合，也不证明两次枚举间不可见的瞬生瞬灭进程或整个采集窗的隔离。
"""
from copy import deepcopy


def _require(condition, reason):
    """不满足离线协议时以稳定原因码拒绝；异常不能转换为默认通过。"""
    if not condition:
        raise ValueError(reason)


def _integer(value, minimum):
    """严格区分整数与布尔值，防止True冒充PID、启动tick或inode。"""
    return type(value) is int and value >= minimum


def _pids(values):
    """要求非空、唯一的完整枚举；重复项不能用来充当已读分母。"""
    return (type(values) is list and bool(values)
            and all(_integer(pid, 1) for pid in values)
            and len(set(values)) == len(values))


def _file_identity(value):
    """映射文件按设备主号、次号和inode联合识别，不使用路径名或摘要替代。"""
    return (type(value) is list and len(value) == 3
            and all(_integer(item, 0) for item in value))


def validate_inventory(ledger):
    """逐项核对已保存的扫描账本，返回有限扫描结论或抛出ValueError。

输入来自受信读取器的一次采集，非外部用户提交的可信声明。此函数无I/O副作用，
不鉴定证据来源真实性，也不签发探针或业务许可；根命名空间等既有门控仍需另验。
"""
    # 先校验版本和固定扫描范围；结束集合变化必须保留失败，不补扫新PID凑成功。
    _require(type(ledger) is dict and type(ledger.get('version')) is int
             and ledger['version'] == 1, 'ledger_version')
    initial, final = ledger.get('initial_pids'), ledger.get('final_pids')
    _require(_pids(initial), 'census_initial')
    _require(_pids(final) and set(initial) == set(final), 'census_changed')
    target, target_file = ledger.get('target_pid'), ledger.get('target_file')
    _require(_integer(target, 1) and target in initial, 'target_missing')
    _require(_file_identity(target_file) and target_file[2] > 0, 'target_file')

    # 分母依据逐PID集合，不信任scanned/enumerated等派生计数；不能删掉中途退出记录。
    rows = ledger.get('rows')
    _require(type(rows) is list and all(type(row) is dict for row in rows), 'process_coverage')
    row_pids = [row.get('pid') for row in rows]
    _require(_pids(row_pids) and set(row_pids) == set(initial), 'process_coverage')
    mappers = []
    for row in rows:
        # 缺失错误字段也不等价于无错误；已退出不能代替未完成的映射或末次身份读取。
        _require('error' in row and row['error'] is None, 'process_unproven')
        before, after = row.get('before'), row.get('after')
        _require(type(before) is dict and type(after) is dict, 'process_identity')
        for identity in (before, after):
            _require(_integer(identity.get('pid'), 1) and identity['pid'] == row['pid']
                     and _integer(identity.get('start_ticks'), 1)
                     and type(identity.get('anchor')) is str and bool(identity['anchor']),
                     'process_identity')
        _require(before == after, 'process_identity')

        # 完整EOF与实际解析后的文件标识均需存在；空映射只对确实读到EOF的进程有意义。
        maps = row.get('maps')
        _require(type(maps) is dict and maps.get('eof') is True
                 and type(maps.get('files')) is list
                 and all(_file_identity(value) for value in maps['files']), 'maps_incomplete')
        if target_file in maps['files']:
            mappers.append(row['pid'])
    _require(mappers == [target], 'shared_or_missing_inode')

    # 明确限制结论：扫描顺序读取不能自动成为全时间窗的隔离证明或业务准入信号。
    return {'scan_complete': True, 'observed_mappers': mappers,
            'process_count': len(rows), 'isolation_authorized': False,
            'scope': 'per_process_scan_ledger_only'}


def collect_inventory(reader, target_pid, target_file):
    """通过注入接口执行一次有界扫描并返回完整账本，不调用验证器或发放许可。

reader.enumerate_pids()只允许起止各一次；open_process(pid)须返回稳定proc目录句柄，
其identity()/read_maps()/close()分别提供身份、完整读取的设备/inode列表和释放动作。
每PID只开一次，按前身份→maps→后身份读取。OSError保留阶段和errno；其他编程错误
直接抛出，仍关闭已打开句柄。调用方必须保存返回账本后验证，不能仅保存成功子集。
"""
    initial = deepcopy(reader.enumerate_pids())
    _require(_pids(initial), 'census_initial')
    ledger = {'version': 1, 'initial_pids': list(initial), 'final_pids': None,
              'target_pid': target_pid, 'target_file': list(target_file), 'rows': []}
    for pid in initial:
        # 先登记分母，再执行可能失败的读取；打开前消失也必须留下明确失败记录。
        row = {'pid': pid, 'before': None, 'maps': None, 'after': None, 'error': None}
        ledger['rows'].append(row)
        handle, stage = None, 'open'
        try:
            handle = reader.open_process(pid)
            stage = 'before'
            # 外部读取器可能复用缓存字典，必须保存当时值，不能让后读重写前读证据。
            row['before'] = deepcopy(handle.identity())
            stage = 'maps'
            row['maps'] = deepcopy(handle.read_maps())
            stage = 'after'
            row['after'] = deepcopy(handle.identity())
        except OSError as error:
            # 不根据ENOENT/ESRCH推断未映射，更不将KeyError等逻辑错误伪装成进程退出。
            row['error'] = {'stage': stage, 'errno': error.errno}
        finally:
            if handle is not None:
                handle.close()
    # 集合变化不触发循环补扫；校验阶段会保留并拒绝这一次完整失败记录。
    ledger['final_pids'] = deepcopy(reader.enumerate_pids())
    return ledger
