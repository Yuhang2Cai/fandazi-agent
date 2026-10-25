"""自有目标受控映射生命周期与原安装前守卫的关联，不签发真实安装许可。

读取器只访问当前进程，离散完整EOF不能证明两次读取间的连续内核覆盖。
校验器保留额外映射负例及原账本拒绝，不把自有目标的新记录补进旧扫描。
"""
import os
import time

from .preinstall import validate_preinstall
from .proc_isolation import _integer, _require, _file_identity

# 上限用于发现不完整或意外过大的输入，超过后拒绝，不能截断后继续判通过。
MAPS_LIMIT = 8 * 1024 * 1024
STAT_LIMIT = 64 * 1024
PHASES = ('created', 'sealed', 'mapped', 'extra_mapping', 'alias_closed', 'preinstall', 'released')
COUNTS = (0, 0, 1, 2, 1, 1, 0)


def validate_read_budget(observations, limits):
    """启动前合计原后端一次线程前置和逐状态读取，超限拒绝且不执行任何I/O。

此合计绑定未修改的LinuxOwnerOps.restrict_self实现；调用方仍须冻结其源码。
只核预算，不授权删减七状态或将单元测试的六次边界配置用作真实方案。
"""
    _require(_integer(observations, 0) and type(limits) is dict
             and set(limits) == {'maps', 'stat', 'threads'}
             and all(_integer(value, 0) for value in limits.values()), 'read_budget_input')
    # 后端在创建前已检查当前线程一次；不能只累计观测循环而漏掉共享依赖的读取。
    required = dict(maps=observations, stat=observations, threads=observations + 1)
    _require(required['threads'] <= limits['threads'], 'thread_read_budget')
    _require(required['maps'] <= limits['maps'] and required['stat'] <= limits['stat'],
             'file_read_budget')
    return required


def parse_maps(data, target_file, eof):
    """解析全部maps行后按设备主次号/inode筛选，返回地址和权限，不信任路径名。"""
    _require(type(data) is bytes and 0 < len(data) <= MAPS_LIMIT and data.endswith(b'\n')
             and eof is True and _file_identity(target_file), 'maps_incomplete')
    mappings = []
    previous_end = 0
    try:
        # 即使某行不是目标文件，解析损坏也代表整体读取不可信，不能跳过它。
        for line in data.decode('utf-8').splitlines():
            fields = line.split(None, 5)
            _require(len(fields) >= 5, 'maps_format')
            bounds, perms, offset, device, inode = fields[:5]
            start, end = [int(value, 16) for value in bounds.split('-')]
            major, minor = [int(value, 16) for value in device.split(':')]
            offset, inode = int(offset, 16), int(inode)
            _require(start >= previous_end and end > start and min(major, minor, offset, inode) >= 0
                     and len(perms) == 4 and perms[0] in 'r-' and perms[1] in 'w-'
                     and perms[2] in 'x-' and perms[3] in 'ps', 'maps_format')
            previous_end = end
            if [major, minor, inode] == target_file:
                mappings.append(dict(start=start, end=end, perms=perms, offset=offset))
    except (UnicodeError, TypeError, ValueError) as exc:
        raise ValueError('maps_format') from exc
    return mappings


def read_self_snapshot(phase, target_file):
    """有界读取当前maps/stat和线程集合，返回一次观测；不接收任意PID或路径。"""
    _require(phase in PHASES and _file_identity(target_file), 'snapshot_input')
    # 使用self别名只读取本任务助手；读到上限加一就拒绝，保留EOF语义。
    with open('/proc/self/maps', 'rb') as stream:
        data = stream.read(MAPS_LIMIT + 1)
    maps = parse_maps(data, target_file, len(data) <= MAPS_LIMIT)
    with open('/proc/self/stat', 'rb') as stream:
        stat = stream.read(STAT_LIMIT + 1)
    _require(0 < len(stat) <= STAT_LIMIT and stat.endswith(b'\n'), 'stat_incomplete')
    # comm可以含空格和括号，按最后右括号分离固定字段，starttime是剩余字段19。
    end = stat.rfind(b')')
    _require(end > 0, 'stat_format')
    fields = stat[end + 1:].split()
    _require(len(fields) > 19, 'stat_format')
    pid, ticks = int(stat[:stat.index(b' ')]), int(fields[19])
    _require(pid == os.getpid() and ticks > 0, 'self_identity')
    threads = sorted(int(name) for name in os.listdir('/proc/self/task'))
    return dict(phase=phase, ns=time.monotonic_ns(), pid=pid, start_ticks=ticks,
                file=list(target_file), threads=threads, maps_eof=True, maps=maps)


def check_single_mapping(row, page_size):
    """安装前仅接受一个完整RX页映射；别名、偏移和可写权限都不能放行。"""
    _require(type(row) is dict and type(row.get('maps')) is list and len(row['maps']) == 1,
             'mapping_not_single')
    mapping = row['maps'][0]
    _require(type(mapping) is dict and _integer(page_size, 1)
             and _integer(mapping.get('start'), 1) and _integer(mapping.get('end'), 1)
             and mapping['end'] - mapping['start'] == page_size
             and type(mapping.get('offset')) is int and mapping['offset'] == 0
             and mapping.get('perms') == 'r-xp', 'mapping_shape')
    return dict(mapping)


def validate_lifecycle(rows, expected):
    """核对预登记七状态的身份、顺序、地址与清理，失败抛ValueError而非默认成功。"""
    _require(type(expected) is dict and _integer(expected.get('pid'), 1)
             and _integer(expected.get('start_ticks'), 1) and _file_identity(expected.get('file'))
             and _integer(expected.get('page_size'), 1), 'expected_identity')
    _require(type(rows) is list and len(rows) == len(PHASES), 'lifecycle_phases')
    previous = -1
    primary = None
    for row, phase, count in zip(rows, PHASES, COUNTS):
        # 每一阶段都核身份及读取完整性，不能只验证起点和结束而隐藏中间缺口。
        _require(type(row) is dict and row.get('phase') == phase and _integer(row.get('ns'), 0)
                 and row['ns'] > previous, 'lifecycle_phases')
        previous = row['ns']
        _require(_integer(row.get('pid'), 1) and row['pid'] == expected['pid']
                 and _integer(row.get('start_ticks'), 1) and row['start_ticks'] == expected['start_ticks']
                 and _file_identity(row.get('file')) and row['file'] == expected['file']
                 and type(row.get('threads')) is list and all(_integer(tid, 1) for tid in row['threads'])
                 and row['threads'] == [expected['pid']] and row.get('maps_eof') is True, 'lifecycle_identity')
        _require(type(row.get('maps')) is list and len(row['maps']) == count, 'lifecycle_mapping_count')
        if count == 1:
            actual = check_single_mapping(row, expected['page_size'])
            if primary is None: primary = actual
            _require(actual == primary, 'primary_mapping_changed')
        elif count == 2:
            # 预登记负例必须真的产生第二个不同映射，且保留主映射；不能重复同一行凑数。
            _require(primary in row['maps'] and row['maps'][0] != row['maps'][1], 'alias_not_observed')
            for mapping in row['maps']:
                check_single_mapping({'maps': [mapping]}, expected['page_size'])
            ordered = sorted(row['maps'], key=lambda mapping: mapping['start'])
            _require(ordered[0]['end'] <= ordered[1]['start'], 'alias_overlap')
    return dict(owned_sequence_observed=True, continuous_kernel_coverage=False,
                live_install_allowed=False, scope='controlled_self_mapping_sequence')


def associate_preinstall(rows, identity, ledger, evidence, expected):
    """先核自有序列，再调用原守卫；原错误原样传播，成功也不升级真实许可。"""
    observed = validate_lifecycle(rows, identity)
    # 原guard仍核全部账本、全窗口和来源；本模块没有创建替代账本或补齐旧vanished。
    original = validate_preinstall(ledger, evidence, expected)
    return dict(observed, preinstall_contract=original, live_install_allowed=False)
