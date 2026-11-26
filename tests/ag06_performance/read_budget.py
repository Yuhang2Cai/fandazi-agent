"""一次性诊断助手的Python读取尝试计数，不能替代内核审计或完整隔离证明。

按冻结路径累计open/listdir尝试，包含原后端前置操作。审计hook仅作用于当前
Python进程，安装后不可撤销，禁止在常驻Agent或业务进程安装。原生绕行、其他
进程及全局内核活动不在此计数器的证明范围；调用方必须冻结实际执行源码。
"""
import os
import posixpath
import sys

from .proc_isolation import _integer, _require

# 路径与操作一起固定，不能把打开目录或枚举文件当作原计划读取。
RESOURCES = {
    '/proc/self/maps': ('maps', 'open'),
    '/proc/self/stat': ('stat', 'open'),
    '/proc/self/task': ('threads', 'os.listdir'),
    '/proc/self/status': ('status', 'open'),
    '/sys/kernel/notes': ('kernel_notes', 'open'),
    '/proc/sys/kernel/perf_event_paranoid': ('perf_paranoid', 'open'),
    '/sys/bus/event_source/devices/uprobe/type': ('uprobe_type', 'open'),
    '/case/old-audit.json': ('frozen_input', 'open'),
}


class ReadBudget:
    """保存固定分母与实际尝试次数；超限在Python交给OS之前抛ValueError。"""
    def __init__(self, limits):
        """复制八项非负整数上限，错误输入不安装hook、不执行任何文件操作。"""
        names = {item[0] for item in RESOURCES.values()}
        _require(type(limits) is dict and set(limits) == names
                 and all(_integer(value, 0) for value in limits.values()), 'read_budget_limits')
        self._limits = dict(limits)
        self._counts = dict.fromkeys(names, 0)
        self._installed = False

    def consume(self, event, args):
        """接收Python审计事件；相关路径错误或耗尽时拒绝，非观测导入文件不计入。"""
        if event not in ('open', 'os.listdir'):
            return
        _require(type(args) is tuple and bool(args), 'read_budget_event')
        raw = args[0]
        # 不接受fd代替路径；本轮冻结读取器没有这种调用，不能漏过已打开的proc目录。
        _require(type(raw) in (str, bytes), 'read_budget_path')
        path = os.fsdecode(raw)
        normalized = posixpath.normpath('/' + path.lstrip('/')) if path.startswith('/') else path
        protected = (normalized == '/proc' or normalized.startswith('/proc/')
                     or normalized == '/sys' or normalized.startswith('/sys/')
                     or normalized in RESOURCES)
        if not protected:
            return
        _require(path == normalized and path in RESOURCES, 'read_budget_unlisted_path')
        resource, required_event = RESOURCES[path]
        _require(event == required_event, 'read_budget_operation')
        if event == 'open':
            # open审计同时提供mode和flags，必须核对二者，避免None模式掩盖写入flags。
            _require(len(args) == 3 and args[1] in ('r', None)
                     and type(args[2]) is int and args[2] >= 0
                     and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND) == 0,
                     'read_budget_readonly')
        else:
            _require(len(args) == 1, 'read_budget_event')
        # 被守卫阻止的额外尝试不交给OS，也不改变已执行尝试分母。
        _require(self._counts[resource] < self._limits[resource], 'read_budget_exhausted:' + resource)
        self._counts[resource] += 1

    def counts(self):
        """返回计数副本，外部不能通过修改结果恢复预算。"""
        return dict(self._counts)

    def finish(self):
        """结束时必须逐项刚好符合冻结预期，少读不等价于完成证明。"""
        _require(self._counts == self._limits, 'read_budget_incomplete')
        return self.counts()

    def install_self_audit(self, *, allow_irreversible=False):
        """显式允许后仅为当前一次性助手安装一次hook；此操作无法回滚。"""
        _require(allow_irreversible is True and not self._installed, 'explicit_single_audit_required')
        sys.addaudithook(self.consume)
        self._installed = True
