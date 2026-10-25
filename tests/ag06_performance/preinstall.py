"""AG06从目标创建到探针安装前的离线隔离协议守卫。

本模块依赖严格逐进程账本，仅检查冻结输入、状态顺序与证据结构，没有操作系统
排他后端、内核观察源或探针安装接口。合成回执不具备真实性，任何成功结果都保持
live_install_allowed=False；调用方不得把offline_contract_complete当作真实准入。
文件封印候选不改变数据库持久化策略，也不能替代全部映射者与共享mm的排他证明。
"""
import hashlib
import json
import re

from .proc_isolation import _integer, _require, validate_inventory

# 创建前必须开始观察，封印在目标绑定之前，静止与扫描完成后才形成安装前检查点。
PHASES = ('observer_started', 'inode_created', 'content_sealed', 'target_bound',
          'target_quiesced', 'inventory_complete', 'preinstall_checked')
CHANNELS = ('lifecycle', 'mapping', 'file_integrity', 'namespace')
# 四个封印分别阻止追加/撤销封印、缩短、增长和写入；仅FUTURE_WRITE不够。
REQUIRED_SEALS = 0x01 | 0x02 | 0x04 | 0x08


def _hex(value, length):
    """固定标识按十六进制验证；字符串长度本身不能证明有效摘要格式。"""
    return type(value) is str and re.fullmatch('[0-9a-f]{' + str(length) + '}', value) is not None


def _tasks(rows):
    """任务成员须有唯一TID、代次及mm标识，布尔值不能冒充身份数字。"""
    return (type(rows) is list and bool(rows)
            and all(type(row) is dict and _integer(row.get('tid'), 1)
                    and _integer(row.get('start_ticks'), 1)
                    and type(row.get('mm')) is str and bool(row['mm']) for row in rows)
            and len({row['tid'] for row in rows}) == len(rows))


def validate_preinstall(ledger, evidence, expected):
    """核对纯离线安装前协议，失败抛ValueError原因码，无I/O或输入修改。

ledger必须保留每个枚举进程的完整读取事实；expected来自独立冻结输入，不能由
待验evidence反向生成。所有来源及排他回执在这里仅作结构校验，不能凭自报字段
升级成已验证后端。真实模式明确拒绝，旧扫描缺口也不能由新日志覆盖。
"""
    # 初始账本先验：即使后续协议看似完整，中途消失的进程也必须原样拒绝。
    validate_inventory(ledger)
    _require(type(evidence) is dict and evidence.get('mode') == 'offline_contract', 'offline_mode_only')
    _require(type(expected) is dict and type(expected.get('binding')) is dict, 'binding')
    binding = evidence.get('binding')
    _require(type(binding) is dict and binding == expected['binding'], 'binding')
    for name, size in [('kernel_build_id', 40), ('btf_sha256', 64),
                       ('elf_sha256', 64), ('inventory_sha256', 64)]:
        _require(_hex(binding.get(name), size), 'binding')
    _require(type(binding.get('run_id')) is str and bool(binding['run_id'])
             and binding.get('root_namespace') == 'pid:[4026531836]'
             and binding.get('clock_id') == 'single-kernel-monotonic', 'binding')
    target_row = next(row for row in ledger['rows'] if row['pid'] == ledger['target_pid'])
    _require(type(binding.get('target_pid')) is int and binding['target_pid'] == ledger['target_pid']
             and type(binding.get('target_start_ticks')) is int
             and binding['target_start_ticks'] == target_row['before']['start_ticks']
             and binding.get('target_file') == ledger['target_file'], 'binding')
    digest = hashlib.sha256(json.dumps(ledger, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    _require(binding['inventory_sha256'] == digest, 'inventory_binding')

    # 全部生命周期检查点必须出现且顺序严格；不能只提交末态或删掉异常变化。
    journal = evidence.get('journal')
    _require(type(journal) is list and len(journal) == len(PHASES), 'phase_order')
    previous, times = -1, {}
    for index, (row, phase) in enumerate(zip(journal, PHASES)):
        _require(type(row) is dict and type(row.get('seq')) is int and row['seq'] == index
                 and row.get('kind') == phase and _integer(row.get('ns'), 0)
                 and row['ns'] > previous, 'phase_order')
        previous = row['ns']; times[phase] = row['ns']
    _require(_integer(evidence.get('scan_start_ns'), 0)
             and times['target_quiesced'] <= evidence['scan_start_ns'] < times['inventory_complete'],
             'phase_order')
    _require(type(evidence.get('changes')) is list and not evidence['changes'], 'preinstall_change')

    # 内容封印与摘要回读是两个条件；只读挂载、错误返回和仅限制未来写均不接受。
    inode = evidence.get('inode')
    _require(type(inode) is dict and inode.get('backend') == 'sealed_memfd_proposal'
             and inode.get('file') == binding['target_file']
             and inode.get('before_sha256') == binding['elf_sha256']
             and inode.get('after_sha256') == binding['elf_sha256']
             and type(inode.get('seal_return')) is int and inode['seal_return'] == 0
             and _integer(inode.get('seals_readback'), 0)
             and inode['seals_readback'] & REQUIRED_SEALS == REQUIRED_SEALS, 'inode_contract')

    # 排他控制早于inode创建，检查点尚未释放且未过期；这不是后端有效性的证明。
    lease = evidence.get('lease')
    _require(type(expected.get('lease_id')) is str and bool(expected['lease_id'])
             and type(lease) is dict and lease.get('id') == expected['lease_id']
             and _integer(lease.get('acquired_ns'), 0)
             and lease['acquired_ns'] < times['inode_created']
             and _integer(lease.get('expires_ns'), 0)
             and lease['expires_ns'] > times['preinstall_checked']
             and 'released_ns' in lease and lease['released_ns'] is None, 'exclusion_lease')

    # 核对所有自有线程的代次/mm和停止集合，不能用leader静止替代线程组静止。
    tasks, before, after = expected.get('tasks'), evidence.get('tasks_before'), evidence.get('tasks_after')
    _require(_tasks(tasks) and _tasks(before) and _tasks(after) and before == tasks and after == tasks,
             'target_tasks')
    leaders = [row for row in tasks if row['tid'] == binding['target_pid']]
    _require(len(leaders) == 1 and leaders[0]['start_ticks'] == binding['target_start_ticks']
             and all(row['mm'] == leaders[0]['mm'] for row in tasks), 'target_tasks')
    stopped = evidence.get('stopped_tids')
    _require(type(stopped) is list and all(_integer(tid, 1) for tid in stopped)
             and len(stopped) == len(tasks) and len(set(stopped)) == len(stopped)
             and set(stopped) == {row['tid'] for row in tasks}, 'target_tasks')

    # 按冻结CPU集合逐项检查覆盖与三种原生损失；计数回绕/重置也不能当成没有丢失。
    cpus, coverage = expected.get('cpus'), evidence.get('coverage')
    _require(type(cpus) is list and bool(cpus) and all(_integer(cpu, 0) for cpu in cpus)
             and len(set(cpus)) == len(cpus) and _hex(expected.get('source_version'), 64)
             and type(coverage) is dict and coverage.get('source_version') == expected['source_version'],
             'source_coverage')
    channels, rows = coverage.get('channels'), coverage.get('cpu_rows')
    _require(type(channels) is list and all(type(name) is str for name in channels)
             and sorted(channels) == sorted(CHANNELS)
             and type(rows) is list and len(rows) == len(cpus)
             and all(type(row) is dict and _integer(row.get('cpu'), 0) for row in rows)
             and sorted(row['cpu'] for row in rows) == sorted(cpus), 'source_coverage')
    for row in rows:
        _require(_integer(row.get('begin_ns'), 0) and _integer(row.get('end_ns'), 0)
                 and row['begin_ns'] <= times['observer_started']
                 and row['end_ns'] >= times['preinstall_checked'], 'source_coverage')
        for name in ('overrun', 'commit_overrun', 'dropped_events'):
            counts = row.get(name)
            _require(type(counts) is list and len(counts) == 2
                     and all(_integer(count, 0) for count in counts)
                     and counts[0] == counts[1], 'source_coverage')

    # 不能配置或由输入覆盖这些false值；下一步真实来源/排他后端未实现就不安装。
    return {'offline_contract_complete': True, 'live_install_allowed': False,
            'kernel_source_verified': False, 'exclusion_backend_verified': False,
            'scope': 'creation_to_preinstall_contract_only'}
