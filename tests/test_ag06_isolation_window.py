"""全窗口隔离协议的离线测试；合成事件不等于真实内核来源完整性证明。"""
import copy
import hashlib
import importlib
import importlib.util
import json
import unittest

from tests.test_ag06_proc_handles import PosixBoundary
from tests.ag06_performance.proc_handles import ProcReader
from tests.ag06_performance.proc_isolation import collect_inventory


def fixture():
    """通过适配器真实逻辑生成初始账本，并构造四类观察通道的完整合成协议。"""
    ops = PosixBoundary()
    with ProcReader(1, (8, 1), ops=ops) as reader:
        ledger = collect_inventory(reader, 10, [8, 64, 700])
    binding = {'run_id': 'offline-case', 'root_namespace': 'pid:[4026531836]',
               'target_pid': 10, 'target_start_ticks': 1000, 'target_file': [8, 64, 700],
               'elf_sha256': 'a' * 64, 'clock_id': 'single-kernel-monotonic',
               'inventory_sha256': hashlib.sha256(json.dumps(ledger, sort_keys=True,
                   separators=(',', ':')).encode()).hexdigest()}
    names = ('lifecycle', 'mapping', 'file_integrity', 'namespace')
    expected = {'binding': copy.deepcopy(binding), 'source_versions': {name: 'b' * 64 for name in names}}
    evidence = {'mode': 'offline_contract', 'binding': binding,
                'scan_start_ns': 10, 'scan_end_ns': 20, 'probe_on_ns': 30, 'probe_off_ns': 40,
                'streams': [{'name': name, 'source_version': 'b' * 64,
                             'lost_events': 0, 'lost_buffers': 0,
                             'events': [{'seq': 0, 'ns': 1, 'kind': 'begin'},
                                        {'seq': 1, 'ns': 50, 'kind': 'end'}]} for name in names]}
    return ledger, evidence, expected


class WindowTests(unittest.TestCase):
    """任何窗口缺口或瞬时共享都拒绝；合成协议成功仍不签发真实许可。"""
    def validate(self, ledger, evidence, expected):
        """测试先明确检查器存在，再执行真正的离线协议逻辑。"""
        name = 'tests.ag06_performance.isolation_window'
        self.assertIsNotNone(importlib.util.find_spec(name), 'continuous window guard is required')
        return importlib.import_module(name).validate_window(ledger, evidence, expected)

    def test_full_composition_has_no_live_authorization(self):
        """适配器→账本→全窗组合通过只意味着离线协议闭合。"""
        result = self.validate(*fixture())
        self.assertTrue(result['offline_contract_complete'])
        self.assertFalse(result['isolation_authorized'])
        self.assertFalse(result['kernel_source_verified'])

    def test_scan_gap_is_not_repaired_by_complete_stream(self):
        """全窗日志声称完整也不能补齐初始未读进程。"""
        ledger, evidence, expected = fixture()
        ledger['rows'][1]['error'] = {'stage': 'maps', 'errno': 3}
        with self.assertRaisesRegex(ValueError, '^process_unproven$'):
            self.validate(ledger, evidence, expected)

    def test_source_binding_and_inventory_tampering_fail(self):
        """本轮身份、来源版本或账本摘要漂移不能靠修改证据自报值放行。"""
        for change in ('run', 'source', 'inventory', 'real_mode'):
            with self.subTest(change=change):
                ledger, evidence, expected = fixture()
                if change == 'run':
                    evidence['binding']['run_id'] = 'other-run'
                elif change == 'source':
                    evidence['streams'][0]['source_version'] = 'c' * 64
                elif change == 'inventory':
                    ledger['rows'][1]['before']['start_ticks'] += 1
                    ledger['rows'][1]['after']['start_ticks'] += 1
                else:
                    evidence['mode'] = 'real'
                with self.assertRaises(ValueError):
                    self.validate(ledger, evidence, expected)

    def test_all_channels_and_contiguous_sequences_required(self):
        """少通道、重复通道、丢事件、丢缓冲或序列断档都不是完整观察。"""
        for change in ('missing', 'duplicate', 'events', 'buffers', 'sequence', 'unknown'):
            with self.subTest(change=change):
                ledger, evidence, expected = fixture()
                streams = evidence['streams']
                if change == 'missing':
                    streams.pop()
                elif change == 'duplicate':
                    streams[1] = copy.deepcopy(streams[0])
                elif change in ('events', 'buffers'):
                    streams[0]['lost_' + change] = 1
                elif change == 'sequence':
                    streams[0]['events'][-1]['seq'] = 2
                else:
                    streams[0]['events'][-1]['kind'] = 'unknown'
                with self.assertRaises(ValueError):
                    self.validate(ledger, evidence, expected)

    def test_observation_must_enclose_scan_and_probe_window(self):
        """开始太晚、结束太早、倒序或布尔时间都拒绝，不能只看探针命中的时段。"""
        for field, value in [('scan_start_ns', 0), ('scan_end_ns', 35),
                             ('probe_off_ns', 55), ('probe_on_ns', True)]:
            with self.subTest(field=field):
                ledger, evidence, expected = fixture()
                evidence[field] = value
                with self.assertRaises(ValueError):
                    self.validate(ledger, evidence, expected)

    def test_transient_target_mapping_never_erased_by_later_exit(self):
        """窗口内先共享后退出仍失败，不能按末态安全或仅看探针命中记录裁剪。"""
        ledger, evidence, expected = fixture()
        events = evidence['streams'][1]['events']
        events[1:1] = [{'seq': 1, 'ns': 31, 'kind': 'map', 'pid': 20,
                        'start_ticks': 2000, 'file': [8, 64, 700]},
                       {'seq': 2, 'ns': 32, 'kind': 'unmap', 'pid': 20,
                        'start_ticks': 2000, 'file': [8, 64, 700]}]
        events[-1]['seq'] = 3
        with self.assertRaisesRegex(ValueError, '^target_mapping_changed$'):
            self.validate(ledger, evidence, expected)

    def test_target_identity_file_and_namespace_changes_fail(self):
        """目标退出/exec/fork继承、文件写入替换和根视图变化均破坏固定窗口。"""
        for index, event in [(0, {'kind': 'exit', 'pid': 10, 'start_ticks': 1000, 'target_mapped': False}),
                             (0, {'kind': 'exec', 'pid': 10, 'start_ticks': 1000, 'target_mapped': False}),
                             (0, {'kind': 'fork', 'pid': 20, 'start_ticks': 2000, 'parent_pid': 10,
                                  'target_mapped': True}),
                             (2, {'kind': 'write', 'file': [8, 64, 700]}),
                             (2, {'kind': 'replace', 'file': [8, 64, 700]}),
                             (3, {'kind': 'mount_change'})]:
            with self.subTest(event=event):
                ledger, evidence, expected = fixture()
                event = dict(event, seq=1, ns=35)
                evidence['streams'][index]['events'].insert(1, event)
                evidence['streams'][index]['events'][-1]['seq'] = 2
                with self.assertRaises(ValueError):
                    self.validate(ledger, evidence, expected)

    def test_unrelated_activity_requires_explicit_mapping_evidence(self):
        """允许确证无目标映射的无关生命周期，但缺少这个字段不能默认为无关。"""
        ledger, evidence, expected = fixture()
        event = {'seq': 1, 'ns': 35, 'kind': 'exit', 'pid': 20,
                 'start_ticks': 2000, 'target_mapped': False}
        events = evidence['streams'][0]['events']
        events.insert(1, event)
        events[-1]['seq'] = 2
        self.assertTrue(self.validate(ledger, evidence, expected)['offline_contract_complete'])
        del event['target_mapped']
        with self.assertRaises(ValueError):
            self.validate(ledger, evidence, expected)


if __name__ == '__main__':
    unittest.main()
