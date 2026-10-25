"""E8KO 定向验证：接口申请不能被误写成来源覆盖或真实探针安装。"""
import ctypes
import importlib.util
import struct
import unittest


class ObserverPreflightTests(unittest.TestCase):
    """只使用替身系统调用；测试进程不申请内核对象。"""

    def setUp(self):
        """缺模块时触发指定断言，避免把导入错误当有效红测试。"""
        self.assertIsNotNone(importlib.util.find_spec('tests.ag06_performance.observer_preflight'),
                             'E8KO 必须提供固定参数且不附着的内核接口前置实现')
        from tests.ag06_performance import observer_preflight
        self.module = observer_preflight

    def test_fixed_abi_and_no_attach(self):
        """核对实际传入的字节和调用参数，禁止替换为全CPU事件或附着命令。"""
        seen = []

        def fake(number, *args):
            """读取仍存活的 ctypes 缓冲区，只检查固定 ABI。"""
            seen.append(number)
            if number == 298:
                self.assertEqual(args[1:], (0, -1, -1, 8))
                raw = ctypes.string_at(args[0], 64)
                self.assertEqual(struct.unpack_from('<IIQ', raw), (1, 64, 9))
                self.assertEqual(struct.unpack_from('<Q', raw, 40)[0], 97)
                self.assertEqual(raw[16:40], bytes(24))
            else:
                self.assertEqual(number, 321)
                self.assertEqual((args[0], args[2]), (5, 72))
                raw = ctypes.string_at(args[1], 72)
                self.assertEqual(struct.unpack_from('<II', raw), (5, 2))
                insns, license_pointer = struct.unpack_from('<QQ', raw, 8)
                self.assertEqual(ctypes.string_at(insns, 16), bytes.fromhex('b7000000000000009500000000000000'))
                self.assertEqual(ctypes.string_at(license_pointer, 4), b'GPL\0')
                self.assertEqual(raw[40:], bytes(32))
            return -1, 1

        result = self.module.run_preflight(fake, lambda fd: self.fail('拒绝时无fd可关闭'))
        self.assertEqual(seen, [298, 321])
        self.assertFalse(result['interfaces_available'])
        self.assertFalse(result['continuous_source_verified'])
        self.assertEqual(result['attach_calls'], 0)

    def test_success_closes_every_fd_without_claiming_coverage(self):
        """即便两个接口都成功，也只确认申请与释放，不授权安装。"""
        closed = []
        fds = iter([21, 22])
        result = self.module.run_preflight(lambda *args: (next(fds), 0), closed.append)
        self.assertEqual(closed, [21, 22])
        self.assertTrue(result['interfaces_available'])
        self.assertFalse(result['continuous_source_verified'])
        self.assertFalse(result['live_install_allowed'])

    def test_errors_and_cleanup_stop(self):
        """EINVAL 不能归因为权限；关闭异常必须阻止第二个申请。"""
        errors = iter([22, 13])
        result = self.module.run_preflight(lambda *args: (-1, next(errors)), lambda fd: None)
        self.assertEqual([r['outcome'] for r in result['results']], ['invalid_request', 'permission_denied'])
        calls = []

        def failed_close(fd):
            """模拟清理失败，不吞掉原异常或继续申请。"""
            raise OSError('关闭失败')

        with self.assertRaisesRegex(OSError, '关闭失败'):
            self.module.run_preflight(lambda *args: (calls.append(args) or 23, 0), failed_close)
        self.assertEqual(len(calls), 1)

    def test_environment_gate(self):
        """非固定架构、权限扩大或隔离策略改变时，在真实调用之前拒绝。"""
        good = dict(system='Linux', machine='x86_64', uid=65534,
                    CapEff='0000000000000000', CapPrm='0000000000000000',
                    CapBnd='0000000000000000', NoNewPrivs='1', Seccomp='2',
                    notes_sha256='d6d44cecd0bf437bb482e17bb67fffc7c1cd7b3d41daad805fd1b6fc82be2179')
        self.module.validate_environment(good)
        for key, value in [('uid', 0), ('machine', 'aarch64'), ('CapEff', '1'),
                           ('CapPrm', '1'), ('CapBnd', '1'), ('NoNewPrivs', '0'),
                           ('Seccomp', '0'), ('notes_sha256', 'wrong')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.module.validate_environment({**good, key: value})


if __name__ == '__main__':
    unittest.main()
