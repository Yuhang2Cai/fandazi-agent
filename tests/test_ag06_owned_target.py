"""自有合成目标后端的离线边界测试；不在测试进程施加Linux限制。"""
import importlib
import importlib.util
import unittest


class Ops:
    """只替换OS边界，后端的写入循环、校验顺序与清理均运行真实代码。"""
    def __init__(self, fail=None):
        """初始化可追踪的单个合成fd；fail指定唯一故障阶段。"""
        self.fail = fail
        self.calls, self.data, self.seals = [], bytearray(), 0
        self.pid, self.fd_closed, self.map_closed = 10, False, False

    def owner_pid(self):
        """提供可变身份，复现错误跨进程复用句柄。"""
        return self.pid

    def restrict_self(self):
        """登记限制先于创建；实际失败不能继续产生资源。"""
        self.calls.append('restrict')
        if self.fail == 'restrict': raise OSError('restrict')

    def create(self):
        """返回合成fd，测试不接受外部现成文件。"""
        self.calls.append('create'); return 7

    def inheritable(self, fd):
        """故障模式可模拟CLOEXEC未生效。"""
        return self.fail == 'inherit'

    def identity(self, fd):
        """大小随写入增长，设备/inode固定。"""
        return (8, 700, len(self.data))

    def write(self, fd, data):
        """每次最多写两字节，确保实际循环正确处理短写和零进度。"""
        if self.fail == 'write': return 0
        count = min(2, len(data)); self.data.extend(data[:count]); return count

    def seal(self, fd):
        """模拟内核封印失败，验证异常清理。"""
        if self.fail == 'seal': raise OSError('seal')
        self.seals = 15

    def get_seals(self, fd):
        """不足的封印不能被摘要相同所掩盖。"""
        return 16 if self.fail == 'readback' else self.seals

    def read(self, fd, size):
        """损坏回读应阻止建立可执行映射。"""
        return b'changed' if self.fail == 'bytes' else bytes(self.data)

    def map_rx(self, fd, size):
        """返回只具有关闭动作的映射替身，是否调用由真实后端决定。"""
        self.calls.append('map')
        if self.fail == 'map': raise OSError('map')
        return self

    def close(self):
        """登记映射释放。"""
        self.map_closed = True

    def close_fd(self, fd):
        """登记fd释放。"""
        self.fd_closed = True


class OwnedTargetTests(unittest.TestCase):
    """验证创建前限制、封印与异常清理，绝不把单文件成功当作全局隔离。"""
    def module(self):
        """缺模块时触发指定断言，不把导入异常作为红证据。"""
        name = 'tests.ag06_performance.owned_target'
        self.assertIsNotNone(importlib.util.find_spec(name), '必须实现自有目标后端')
        return importlib.import_module(name)

    def test_owned_lifetime_short_writes_and_cleanup(self):
        """短写必须补齐；正常退出释放自有资源，真实安装仍未授权。"""
        module = self.module(); ops = Ops()
        with module.OwnedTarget(ops, b'abcdef') as target:
            self.assertEqual(bytes(ops.data), b'abcdef')
            self.assertEqual(ops.calls, ['restrict', 'create', 'map'])
            self.assertFalse(target.receipt()['live_install_allowed'])
        self.assertTrue(ops.fd_closed and ops.map_closed)
        target.close()
        with self.assertRaisesRegex(ValueError, 'target_closed'): target.receipt()

    def test_invalid_payload_does_not_restrict_or_create(self):
        """校验输入先于不可逆限制，非法内容不留下进程状态变化。"""
        module = self.module()
        for payload in [b'', b'x' * 4097, 'text', bytearray(b'x')]:
            with self.subTest(payload_type=type(payload).__name__):
                ops = Ops()
                with self.assertRaises(ValueError): module.OwnedTarget(ops, payload)
                self.assertEqual(ops.calls, [])

    def test_failure_closes_every_owned_resource(self):
        """限制失败不创建；其他阶段失败必须关闭已创建fd，不转成默认成功。"""
        module = self.module()
        for fault in ['restrict', 'inherit', 'write', 'seal', 'readback', 'bytes', 'map']:
            with self.subTest(fault=fault):
                ops = Ops(fault)
                with self.assertRaises((ValueError, OSError)): module.OwnedTarget(ops, b'abc')
                self.assertEqual(ops.fd_closed, fault != 'restrict')
                if fault != 'map': self.assertNotIn('map', ops.calls)

    def test_inherited_object_cannot_act_as_parent(self):
        """模拟跨进程继承后拒绝操作，不能仅凭同一个数字fd继续使用。"""
        module = self.module(); ops = Ops(); target = module.OwnedTarget(ops, b'x')
        ops.pid = 11
        with self.assertRaisesRegex(ValueError, 'owner_changed'): target.receipt()
        with self.assertRaisesRegex(ValueError, 'owner_changed'): target.close()
        ops.pid = 10; target.close()

    def test_filter_denies_process_export_and_alternate_abi(self):
        """解释真实生成的BPF，按独立syscall编号核对拒绝及必要I/O允许。"""
        program = self.module().filter_program()
        def evaluate(number, arch=0xc000003e):
            """仅解释本策略用到的四类指令，未知指令不能假定允许。"""
            index, accumulator = 0, 0
            while index < len(program):
                code, yes, no, value = program[index]
                if code == 0x20: accumulator = {0: number, 4: arch}[value]
                elif code == 0x15: index += yes if accumulator == value else no
                elif code == 0x45: index += yes if accumulator & value else no
                elif code == 0x06: return value
                else: raise AssertionError('未知策略指令')
                index += 1
            raise AssertionError('缺少终止返回')
        for number in [46, 56, 57, 58, 59, 101, 157, 307, 310, 311, 322, 425, 426, 427, 435]:
            self.assertEqual(evaluate(number), 0x50001)
        for number in [0, 1, 3, 9, 39, 61, 72, 77, 319]:
            self.assertEqual(evaluate(number), 0x7fff0000)
        self.assertEqual(evaluate(1, arch=0x40000003), 0x50001)
        self.assertEqual(evaluate(0x40000001), 0x50001)


if __name__ == '__main__':
    unittest.main()
