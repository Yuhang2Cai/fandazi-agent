"""逐进程隔离账本的离线反例；只注入读取边界，不扫描真实进程或访问服务。"""
import copy
import errno
import unittest

from tests.ag06_performance.proc_isolation import collect_inventory, validate_inventory


def complete_ledger():
    """构造两个合成进程的完整账本，只有目标进程映射目标设备和inode。"""
    rows = []
    for pid in (10, 20):
        identity = {'pid': pid, 'start_ticks': pid * 100, 'anchor': f'handle-{pid}'}
        rows.append({'pid': pid, 'before': identity, 'after': copy.deepcopy(identity),
                     'maps': {'eof': True, 'files': [[8, 64, 700 if pid == 10 else 701]]},
                     'error': None})
    return {'version': 1, 'initial_pids': [10, 20], 'final_pids': [10, 20],
            'rows': rows, 'target_pid': 10, 'target_file': [8, 64, 700]}


class Reader:
    """按确定时序交付外部读取结果；测试实际扫描循环和异常保留，不模拟验证器结果。"""
    def __init__(self, failure=None, final=None):
        """设置唯一失败阶段和结束枚举，不产生外部副作用。"""
        self.failure, self.final = failure, final
        self.calls, self.closed, self.censuses = [], [], 0

    def enumerate_pids(self):
        """一次起点和一次终点枚举，禁止测试替身偷偷补扫。"""
        self.censuses += 1
        return [10, 20] if self.censuses == 1 or self.final is None else self.final

    def open_process(self, pid):
        """返回作用于单个稳定锚的读取接口；不操作真实文件或进程。"""
        self.calls.append((pid, 'open'))
        if self.failure == (pid, 'open'):
            raise ProcessLookupError(errno.ESRCH, 'synthetic')
        return Process(self, pid)


class Process:
    """合成proc目录句柄；记录读序和关闭，覆盖中途退出不会被重试或漏记。"""
    def __init__(self, reader, pid):
        """绑定测试读取器与合成PID，独立记录身份读取次数。"""
        self.reader, self.pid, self.identities = reader, pid, 0

    def identity(self):
        """模拟同一已打开句柄的身份读取，允许仅末次读取触发退出。"""
        self.identities += 1
        stage = 'before' if self.identities == 1 else 'after'
        self.reader.calls.append((self.pid, stage))
        if self.reader.failure == (self.pid, stage):
            raise ProcessLookupError(errno.ESRCH, 'synthetic')
        return {'pid': self.pid, 'start_ticks': self.pid * 100, 'anchor': f'handle-{self.pid}'}

    def read_maps(self):
        """交付已完整读取的映射标识，不提供其他进程命令行或路径。"""
        self.reader.calls.append((self.pid, 'maps'))
        if self.reader.failure == (self.pid, 'maps'):
            raise PermissionError(errno.EACCES, 'synthetic')
        return {'eof': True, 'files': [[8, 64, 700 if self.pid == 10 else 701]]}

    def close(self):
        """检查异常后依然释放自有读取句柄。"""
        self.reader.closed.append(self.pid)


class IsolationTests(unittest.TestCase):
    """完整性证明不能用汇总、退出猜测或错误类型吞掉缺项。"""
    def test_complete_scan_does_not_authorize_probe(self):
        """完整离线账本仅闭合扫描证据，不能升级成真实探针许可。"""
        result = validate_inventory(complete_ledger())
        self.assertTrue(result['scan_complete'])
        self.assertFalse(result['isolation_authorized'])
        self.assertEqual(result['observed_mappers'], [10])

    def test_missing_row_cannot_be_replaced_by_aggregate(self):
        """复现旧门控只看计数的问题：计数再好也不能代替缺少的PID记录。"""
        ledger = complete_ledger()
        ledger['rows'].pop()
        ledger.update(scanned=2, enumerated=2, vanished=[])
        with self.assertRaisesRegex(ValueError, '^process_coverage$'):
            validate_inventory(ledger)

    def test_duplicate_row_cannot_fill_denominator(self):
        """重复一个已读PID不能填充另一个未读PID的分母。"""
        ledger = complete_ledger()
        ledger['rows'][1] = copy.deepcopy(ledger['rows'][0])
        with self.assertRaisesRegex(ValueError, '^process_coverage$'):
            validate_inventory(ledger)

    def test_initial_and_final_census_changes_fail(self):
        """新进程、退出或重复枚举都不能通过删分母获得闭合。"""
        for final in ([10], [10, 20, 30], [10, 20, 20]):
            with self.subTest(final=final):
                ledger = complete_ledger()
                ledger['final_pids'] = final
                with self.assertRaisesRegex(ValueError, '^census_changed$'):
                    validate_inventory(ledger)

    def test_pid_reuse_and_anchor_replacement_fail(self):
        """编号未变但启动代次或句柄绑定变化仍然不是同一读取对象。"""
        for key, value in [('start_ticks', 2001), ('anchor', 'another-handle'), ('pid', 21)]:
            with self.subTest(key=key):
                ledger = complete_ledger()
                ledger['rows'][1]['after'][key] = value
                with self.assertRaisesRegex(ValueError, '^process_identity$'):
                    validate_inventory(ledger)

    def test_incomplete_maps_and_invalid_file_identity_fail(self):
        """部分读取、EOF伪值和非法设备/inode标识不算完整映射证据。"""
        for maps in ({'eof': False, 'files': []}, {'eof': 1, 'files': []},
                     {'eof': True, 'files': [[8, 64, True]]},
                     {'eof': True, 'files': [[8, -1, 700]]}):
            with self.subTest(maps=maps):
                ledger = complete_ledger()
                ledger['rows'][1]['maps'] = maps
                with self.assertRaisesRegex(ValueError, '^maps_incomplete$'):
                    validate_inventory(ledger)

    def test_same_inode_different_device_does_not_match(self):
        """必须同时比较设备号和inode，不能把不同设备同编号误判为共享。"""
        ledger = complete_ledger()
        ledger['rows'][1]['maps']['files'] = [[8, 65, 700]]
        self.assertEqual(validate_inventory(ledger)['observed_mappers'], [10])

    def test_shared_or_missing_target_mapping_fails(self):
        """另一进程也映射目标，或目标自己未映射，都阻止探针前置。"""
        for index, files in [(1, [[8, 64, 700]]), (0, [])]:
            with self.subTest(index=index):
                ledger = complete_ledger()
                ledger['rows'][index]['maps']['files'] = files
                with self.assertRaisesRegex(ValueError, '^shared_or_missing_inode$'):
                    validate_inventory(ledger)

    def test_typed_ids_and_target_presence_required(self):
        """布尔值不冒充整数PID，未枚举目标不能靠一条外来记录通过。"""
        for field, value in [('target_pid', True), ('target_pid', 30), ('version', True),
                             ('initial_pids', [10, True]), ('target_file', [8, 64, False])]:
            with self.subTest(field=field):
                ledger = complete_ledger()
                ledger[field] = value
                with self.assertRaises(ValueError):
                    validate_inventory(ledger)

    def test_single_pass_order_and_handle_cleanup(self):
        """每个PID立即完成三段读取，避免先扫全部身份再回头读取maps的长间隔。"""
        reader = Reader()
        ledger = collect_inventory(reader, 10, [8, 64, 700])
        self.assertEqual(reader.calls, [(pid, stage) for pid in (10, 20)
                                      for stage in ('open', 'before', 'maps', 'after')])
        self.assertEqual(reader.closed, [10, 20])
        self.assertEqual(reader.censuses, 2)
        self.assertTrue(validate_inventory(ledger)['scan_complete'])

    def test_every_exit_stage_stays_in_denominator_without_retry(self):
        """打开前、身份前和完整maps之后退出均保留原PID；退出本身不证明从未映射。"""
        for stage in ('open', 'before', 'after'):
            with self.subTest(stage=stage):
                reader = Reader((20, stage))
                ledger = collect_inventory(reader, 10, [8, 64, 700])
                self.assertEqual([r['pid'] for r in ledger['rows']], [10, 20])
                self.assertEqual(ledger['rows'][1]['error'], {'stage': stage, 'errno': errno.ESRCH})
                self.assertEqual(reader.calls.count((20, 'open')), 1)
                self.assertEqual(reader.censuses, 2)
                self.assertEqual(reader.closed, [10] if stage == 'open' else [10, 20])
                with self.assertRaisesRegex(ValueError, '^process_unproven$'):
                    validate_inventory(ledger)

    def test_permission_error_is_not_exit(self):
        """保留权限错误的原阶段/errno，不将不可读伪装为短命进程退出。"""
        ledger = collect_inventory(Reader((20, 'maps')), 10, [8, 64, 700])
        self.assertEqual(ledger['rows'][1]['error'], {'stage': 'maps', 'errno': errno.EACCES})
        with self.assertRaisesRegex(ValueError, '^process_unproven$'):
            validate_inventory(ledger)

    def test_unexpected_programming_error_is_not_suppressed(self):
        """旧代码将KeyError并入vanished；编程或协议错误必须暴露且释放句柄。"""
        reader = Reader()
        original = reader.open_process

        def malformed(pid):
            """只注入读取协议异常，实际扫描与清理仍走被测实现。"""
            process = original(pid)
            process.read_maps = lambda: {}['missing']
            return process

        reader.open_process = malformed
        with self.assertRaises(KeyError):
            collect_inventory(reader, 10, [8, 64, 700])
        self.assertEqual(reader.closed, [10])

    def test_reader_mutation_cannot_rewrite_earlier_identity(self):
        """读取器复用字典时后读不能覆盖前读，避免启动代次变化被别名引用掩盖。"""
        reader = Reader()
        original = reader.open_process

        def aliased(pid):
            """模拟外部读取器重复使用缓存对象，真实驱动必须冻结每次返回内容。"""
            process = original(pid)
            state = {'pid': pid, 'start_ticks': pid * 100, 'anchor': f'handle-{pid}'}
            calls = 0

            def identity():
                """第二次读取修改原字典，代表外部身份发生变化。"""
                nonlocal calls
                calls += 1
                if calls == 2:
                    state['start_ticks'] += 1
                return state

            process.identity = identity
            return process

        reader.open_process = aliased
        ledger = collect_inventory(reader, 10, [8, 64, 700])
        with self.assertRaisesRegex(ValueError, '^process_identity$'):
            validate_inventory(ledger)


if __name__ == '__main__':
    unittest.main()
