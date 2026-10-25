"""安装前隔离协议的定向反例；只运行真实校验函数，不创建进程或安装探针。"""
import copy
import importlib
import importlib.util
import unittest

from tests.test_ag06_isolation_window import fixture as window_fixture


def fixture():
    """复用句柄到扫描账本的组合输入，单独手工定义创建前协议预期。"""
    ledger, _, previous = window_fixture()
    binding = dict(previous['binding'], kernel_build_id='1' * 40, btf_sha256='2' * 64)
    tasks = [{'tid': 10, 'start_ticks': 1000, 'mm': 'mm-generation-1'},
             {'tid': 11, 'start_ticks': 1100, 'mm': 'mm-generation-1'}]
    expected = {'binding': copy.deepcopy(binding), 'tasks': copy.deepcopy(tasks),
                'cpus': [0, 1], 'source_version': '3' * 64, 'lease_id': 'owned-lease-1'}
    phases = ['observer_started', 'inode_created', 'content_sealed', 'target_bound',
              'target_quiesced', 'inventory_complete', 'preinstall_checked']
    evidence = {
        'mode': 'offline_contract', 'binding': binding,
        'journal': [{'seq': i, 'kind': kind, 'ns': ns} for i, (kind, ns)
                    in enumerate(zip(phases, [1, 10, 20, 30, 40, 50, 60]))],
        'scan_start_ns': 41,
        'inode': {'backend': 'sealed_memfd_proposal', 'file': [8, 64, 700],
                  'before_sha256': 'a' * 64, 'after_sha256': 'a' * 64,
                  'seal_return': 0, 'seals_readback': 15},
        'lease': {'id': 'owned-lease-1', 'acquired_ns': 0, 'expires_ns': 70,
                  'released_ns': None},
        'tasks_before': copy.deepcopy(tasks), 'tasks_after': copy.deepcopy(tasks),
        'stopped_tids': [10, 11], 'changes': [],
        'coverage': {'source_version': '3' * 64,
                     'channels': ['lifecycle', 'mapping', 'file_integrity', 'namespace'],
                     'cpu_rows': [{'cpu': cpu, 'begin_ns': 0, 'end_ns': 60,
                                   'overrun': [7, 7], 'commit_overrun': [0, 0],
                                   'dropped_events': [0, 0]} for cpu in [0, 1]]}}
    return ledger, evidence, expected


class PreinstallTests(unittest.TestCase):
    """任何历史缺证或时序空窗拒绝；完整合成协议也不能授权真实安装。"""

    def validate(self, ledger, evidence, expected):
        """先以指定断言捕捉缺失能力，再调用真实校验实现。"""
        name = 'tests.ag06_performance.preinstall'
        self.assertIsNotNone(importlib.util.find_spec(name), '必须提供创建至安装前守卫')
        return importlib.import_module(name).validate_preinstall(ledger, evidence, expected)

    def test_complete_contract_does_not_authorize_install(self):
        """正常流程允许离线结构闭合，但来源、后端、安装三项均不得变为真。"""
        ledger, evidence, expected = fixture()
        before = copy.deepcopy((ledger, evidence, expected))
        result = self.validate(ledger, evidence, expected)
        self.assertTrue(result['offline_contract_complete'])
        for key in ['live_install_allowed', 'kernel_source_verified', 'exclusion_backend_verified']:
            self.assertIs(result[key], False)
        self.assertEqual(before, (ledger, evidence, expected))

    def test_original_scan_gap_is_not_erased(self):
        """即便有完整创建日志，maps阶段消失也必须触发原账本拒绝。"""
        ledger, evidence, expected = fixture()
        ledger['rows'][1]['error'] = {'stage': 'maps', 'errno': 3}
        with self.assertRaisesRegex(ValueError, '^process_unproven$'):
            self.validate(ledger, evidence, expected)

    def test_phase_order_unknown_events_and_time_gaps_fail(self):
        """提前创建、丢阶段、插入未知事件及扫描早于静止均拒绝。"""
        for mutation in ['order', 'missing', 'extra', 'sequence', 'boolean', 'scan']:
            with self.subTest(mutation=mutation):
                ledger, e, x = fixture()
                if mutation == 'order': e['journal'][0]['ns'] = 15
                elif mutation == 'missing': e['journal'].pop(1)
                elif mutation == 'extra': e['journal'].insert(3, {'seq': 3, 'kind': 'external_map', 'ns': 25})
                elif mutation == 'sequence': e['journal'][3]['seq'] = 9
                elif mutation == 'boolean': e['journal'][0]['ns'] = True
                else: e['scan_start_ns'] = 35
                with self.assertRaises(ValueError): self.validate(ledger, e, x)

    def test_mount_readonly_future_write_and_changed_bytes_fail(self):
        """只读卷、仅限制未来写、封印错误及摘要漂移不能代表不可变内容。"""
        for field, value in [('backend', 'readonly_mount'), ('seals_readback', 16),
                             ('seals_readback', True), ('seal_return', -16),
                             ('seal_return', False), ('after_sha256', 'b' * 64),
                             ('file', [8, 64, 701])]:
            with self.subTest(field=field, value=value):
                ledger, e, x = fixture(); e['inode'][field] = value
                with self.assertRaisesRegex(ValueError, '^inode_contract$'):
                    self.validate(ledger, e, x)

    def test_target_reuse_shared_mm_and_unstopped_threads_fail(self):
        """PID代次改变、mm改变、额外共享者或遗漏线程都破坏安装前静止条件。"""
        for mutation in ['generation', 'mm', 'foreign', 'missing', 'stop', 'duplicate']:
            with self.subTest(mutation=mutation):
                ledger, e, x = fixture()
                if mutation == 'generation': e['tasks_after'][0]['start_ticks'] += 1
                elif mutation == 'mm': e['tasks_after'][0]['mm'] = 'another-mm'
                elif mutation == 'foreign': e['tasks_after'].append({'tid': 20, 'start_ticks': 2000, 'mm': 'mm-generation-1'})
                elif mutation == 'missing': e['tasks_before'].pop()
                elif mutation == 'stop': e['stopped_tids'].pop()
                else: e['stopped_tids'] = [10, 10, 11]
                with self.assertRaisesRegex(ValueError, '^target_tasks$'):
                    self.validate(ledger, e, x)

    def test_lease_cannot_start_late_expire_or_release(self):
        """排他控制必须在创建之前取得，并一直持有；已有回执不允许提前释放。"""
        for field, value in [('id', 'other'), ('acquired_ns', 11), ('acquired_ns', 10),
                             ('expires_ns', 60), ('released_ns', 55), ('expires_ns', True)]:
            with self.subTest(field=field):
                ledger, e, x = fixture(); e['lease'][field] = value
                with self.assertRaisesRegex(ValueError, '^exclusion_lease$'):
                    self.validate(ledger, e, x)

    def test_each_cpu_source_and_full_birth_window_required(self):
        """遗漏CPU/通道、开始太晚、提前结束及任一原生损失增加或重置都拒绝。"""
        for mutation in ['cpu_missing', 'cpu_duplicate', 'channel', 'source', 'late', 'early',
                         'overrun', 'commit_overrun', 'dropped_events', 'reset', 'boolean']:
            with self.subTest(mutation=mutation):
                ledger, e, x = fixture(); c = e['coverage']; row = c['cpu_rows'][0]
                if mutation == 'cpu_missing': c['cpu_rows'].pop()
                elif mutation == 'cpu_duplicate': c['cpu_rows'][1]['cpu'] = 0
                elif mutation == 'channel': c['channels'].pop()
                elif mutation == 'source': c['source_version'] = '4' * 64
                elif mutation == 'late': row['begin_ns'] = 11
                elif mutation == 'early': row['end_ns'] = 59
                elif mutation == 'reset': row['overrun'] = [7, 0]
                elif mutation == 'boolean': row['dropped_events'] = [False, False]
                else: row[mutation][-1] += 1
                with self.assertRaisesRegex(ValueError, '^source_coverage$'):
                    self.validate(ledger, e, x)

    def test_transient_changes_not_overridden_by_safe_final_state(self):
        """变化账本只要记录瞬时共享/写入/恢复等异常，末态相同也失败。"""
        for kind in ['external_handle', 'map', 'fork', 'exec', 'namespace', 'write', 'resume', 'unknown']:
            with self.subTest(kind=kind):
                ledger, e, x = fixture(); e['changes'] = [{'kind': kind, 'ns': 45}]
                with self.assertRaisesRegex(ValueError, '^preinstall_change$'):
                    self.validate(ledger, e, x)

    def test_real_mode_binding_and_inventory_tampering_fail(self):
        """独立冻结绑定和原始账本不能被证据自身的声明替换，真实模式当前不支持。"""
        for mutation in ['mode', 'build', 'inventory', 'target', 'malformed']:
            with self.subTest(mutation=mutation):
                ledger, e, x = fixture()
                if mutation == 'mode': e['mode'] = 'real'
                elif mutation == 'build': e['binding']['kernel_build_id'] = 'f' * 40
                elif mutation == 'inventory': ledger['rows'][1]['maps']['files'] = []
                elif mutation == 'target': x['tasks'][0]['tid'] = 99
                else: e['coverage'] = None
                with self.assertRaises(ValueError): self.validate(ledger, e, x)


if __name__ == '__main__':
    unittest.main()
