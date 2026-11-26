"""累计读取预算守卫测试；只注入审计事件，不读取proc或启动容器。"""
import importlib
import importlib.util
import unittest
from unittest.mock import patch


def limits():
    """独立写定新轮27次分母，后端前置包含在threads/status内。"""
    return dict(maps=7,stat=7,threads=8,status=1,kernel_notes=1,perf_paranoid=1,uprobe_type=1,frozen_input=1)


def events():
    """按冻结路径构造事件；线程8次与其他观察7次的差异是本次回归点。"""
    return [('open',('/proc/self/maps','r',0),7),('open',('/proc/self/stat','r',0),7),
            ('os.listdir',('/proc/self/task',),8),('open',('/proc/self/status','r',0),1),
            ('open',('/sys/kernel/notes','r',0),1),('open',('/proc/sys/kernel/perf_event_paranoid','r',0),1),
            ('open',('/sys/bus/event_source/devices/uprobe/type','r',0),1),('open',('/case/old-audit.json','r',0),1)]


class ReadBudgetTests(unittest.TestCase):
    """超限须在真实操作之前拒绝，结束缺项也不能计通过。"""
    def module(self):
        """缺模块触发指定红断言，不将导入错误当作有效失败。"""
        name='tests.ag06_performance.read_budget'
        self.assertIsNotNone(importlib.util.find_spec(name),'必须提供实际读取累计守卫')
        return importlib.import_module(name)

    def test_exact_27_attempts_finish(self):
        """准确27次接受，调用者不能通过修改返回计数篡改内部余额。"""
        gate=self.module().ReadBudget(limits())
        for event,args,count in events():
            for _ in range(count):gate.consume(event,args)
        self.assertEqual(gate.finish(),limits())
        copy=gate.counts();copy['threads']=0
        self.assertEqual(gate.counts()['threads'],8)

    def test_ninth_thread_attempt_is_refused_before_increment(self):
        """预先8次已消费，第9次拒绝且不增加余额，不能悄悄再枚举。"""
        gate=self.module().ReadBudget(limits())
        for _ in range(8):gate.consume('os.listdir',('/proc/self/task',))
        with self.assertRaisesRegex(ValueError,'^read_budget_exhausted:threads$'):
            gate.consume('os.listdir',('/proc/self/task',))
        self.assertEqual(gate.counts()['threads'],8)

    def test_missing_attempts_and_invalid_limits_fail(self):
        """欠项与错误上限都必须拒绝，不按已读数量倒推完成标准。"""
        module=self.module()
        with self.assertRaisesRegex(ValueError,'^read_budget_incomplete$'):module.ReadBudget(limits()).finish()
        for value in [True,-1,1.5]:
            bad=limits();bad['threads']=value
            with self.assertRaises(ValueError):module.ReadBudget(bad)
        bad=limits();bad.pop('status')
        with self.assertRaises(ValueError):module.ReadBudget(bad)

    def test_unknown_protected_paths_and_wrong_operations_fail(self):
        """其他PID、未知sys、路径变体、写模式及目录/文件错配均不能绕过计数。"""
        gate=self.module().ReadBudget(limits())
        cases=[('open',('/proc/2/maps','r',0)),('open',('/sys/unlisted','r',0)),
               ('open',('/proc//self/maps','r',0)),('open',('/proc/self/maps','w',1)),
               ('open',('/proc/self/maps',None,2)),('open',('/proc/self/task','r',0)),
               ('os.listdir',('/proc/self/maps',)),('os.listdir',(5,)),('open',(b'/proc/2/maps','r',0))]
        for event,args in cases:
            with self.subTest(event=event,args=args):
                with self.assertRaises(ValueError):gate.consume(event,args)
        self.assertEqual(sum(gate.counts().values()),0)

    def test_irreversible_install_requires_opt_in(self):
        """默认不触碰当前进程审计hook，避免影响常驻Agent或测试运行器。"""
        module=self.module();gate=module.ReadBudget(limits())
        with patch.object(module.sys,'addaudithook') as hook:
            with self.assertRaises(ValueError):gate.install_self_audit()
            hook.assert_not_called()
            gate.install_self_audit(allow_irreversible=True)
            hook.assert_called_once()


if __name__=='__main__':unittest.main()
