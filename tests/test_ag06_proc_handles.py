"""真实句柄适配器的离线边界测试；合成POSIX层不读取宿主proc或启动服务。"""
import errno
import importlib
import importlib.util
import stat
from types import SimpleNamespace
import unittest

from tests.ag06_performance.proc_isolation import collect_inventory, validate_inventory


def stat_bytes(pid, tick):
    """构造包含空格和右括号的合法stat，用于防止按空格切进程名导致字段错位。"""
    return (f'{pid} (synthetic ) name) ' + ' '.join(['S'] + ['0'] * 18 + [str(tick)]) + '\n').encode()


class PosixBoundary:
    """模拟稳定目录对象和数字路径重绑定；实际解析、限额及关闭仍由适配器执行。"""
    O_RDONLY, O_DIRECTORY, O_NOFOLLOW, O_CLOEXEC = 0, 1, 2, 4

    def __init__(self):
        """只创建内存中的两个进程、目录和文件字节，不执行OS调用。"""
        self.nodes = {}
        for pid in (10, 20):
            self.nodes[pid] = {'ino': pid + 100, 'stat': stat_bytes(pid, pid * 100),
                               'maps': f'1000-2000 r-xp 0000 08:40 {700 if pid == 10 else 701} /private\n'.encode()}
        self.root = {'ino': 1, 'children': self.nodes}
        self.handles = {1: self.root}
        self.positions, self.opened, self.closed = {}, [], []
        self.next_fd = 2
        self.failure = None

    def dup(self, fd):
        """复制目录对象引用，保证测试调用者的原fd不会被适配器关闭。"""
        value = self.next_fd
        self.next_fd += 1
        self.handles[value] = self.handles[fd]
        return value

    def fstat(self, fd):
        """目录设备/inode只与锚对象有关，不因数字PID路径替换而变化。"""
        node = self.handles[fd]
        return SimpleNamespace(st_dev=8, st_ino=node.get('ino', 999),
                               st_mode=stat.S_IFDIR if 'ino' in node else stat.S_IFREG)

    def listdir(self, fd):
        """返回已打开根目录内容；非PID条目不进入分母。"""
        return [str(pid) for pid in self.handles[fd]['children']] + ['self', 'net']

    def open(self, name, flags, *, dir_fd):
        """只接受相对打开；给定dir_fd指向旧目录时不能转向同PID的新目录。"""
        self.opened.append((name, flags, dir_fd))
        if self.failure == name:
            raise PermissionError(errno.EACCES, 'synthetic')
        parent = self.handles[dir_fd]
        node = parent['children'][int(name)] if 'children' in parent else {'data': parent[name]}
        fd = self.next_fd
        self.next_fd += 1
        self.handles[fd] = node
        self.positions[fd] = 0
        return fd

    def read(self, fd, size):
        """故意分小块交付，验证读取器必须读到真实EOF，不能把短读当EOF。"""
        data, pos = self.handles[fd]['data'], self.positions[fd]
        chunk = data[pos:pos + min(size, 7)]
        self.positions[fd] += len(chunk)
        return chunk

    def close(self, fd):
        """释放且记录自有fd，重复关闭会暴露错误。"""
        self.closed.append(fd)
        del self.handles[fd]


class HandleTests(unittest.TestCase):
    """验证真实适配器调用协议；不把合成系统调用边界当作Linux实测证据。"""
    def reader(self, ops, **kwargs):
        """先断言适配器可用，再将合成OS边界交给实际实现。"""
        name = 'tests.ag06_performance.proc_handles'
        self.assertIsNotNone(importlib.util.find_spec(name), 'anchored adapter is required')
        return importlib.import_module(name).ProcReader(1, (8, 1), ops=ops, **kwargs)

    def test_adapter_composes_with_strict_inventory(self):
        """由字节经真实解析/句柄读取再到严格账本，校验整个离线组合而非模拟结果。"""
        ops = PosixBoundary()
        with self.reader(ops) as reader:
            ledger = collect_inventory(reader, 10, [8, 64, 700])
            self.assertTrue(validate_inventory(ledger)['scan_complete'])
        self.assertEqual(set(ops.handles), {1})
        self.assertTrue(all('/' not in name for name, _, _ in ops.opened))
        self.assertTrue(all(flags & ops.O_NOFOLLOW and flags & ops.O_CLOEXEC
                            for _, flags, _ in ops.opened))

    def test_reused_pid_path_cannot_redirect_open_handle(self):
        """PID路径被替换时旧句柄仍读原对象，不允许回退到路径重新寻找进程。"""
        ops = PosixBoundary()
        with self.reader(ops) as reader:
            process = reader.open_process(10)
            before = process.identity()
            ops.nodes[10] = {'ino': 999, 'stat': stat_bytes(10, 999), 'maps': b''}
            self.assertEqual(process.identity(), before)
            self.assertEqual(process.read_maps()['files'], [[8, 64, 700]])
            process.close()
        self.assertEqual(set(ops.handles), {1})

    def test_maps_size_limit_fails_without_leaking(self):
        """超过固定读取上限不是完整EOF，且文件/目录句柄全部释放。"""
        ops = PosixBoundary()
        with self.reader(ops, maps_limit=16) as reader:
            ledger = collect_inventory(reader, 10, [8, 64, 700])
            self.assertEqual(ledger['rows'][0]['error']['errno'], errno.EFBIG)
            with self.assertRaisesRegex(ValueError, '^process_unproven$'):
                validate_inventory(ledger)
        self.assertEqual(set(ops.handles), {1})

    def test_permission_error_and_malformed_maps_fail(self):
        """权限失败或损坏行不能跳行后声称完整读取。"""
        for permission in (True, False):
            with self.subTest(permission=permission):
                ops = PosixBoundary()
                if permission:
                    ops.failure = 'maps'
                else:
                    ops.nodes[10]['maps'] = b'not a mapping\n'
                with self.reader(ops) as reader:
                    ledger = collect_inventory(reader, 10, [8, 64, 700])
                self.assertEqual(ledger['rows'][0]['error']['errno'],
                                 errno.EACCES if permission else errno.EPROTO)
                self.assertEqual(set(ops.handles), {1})

    def test_bad_stat_and_root_identity_fail(self):
        """根fd身份不符或stat损坏必须在证据生成时拒绝。"""
        ops = PosixBoundary()
        ops.root['ino'] = 2
        with self.assertRaisesRegex(ValueError, '^root_anchor$'):
            self.reader(ops)
        self.assertEqual(set(ops.handles), {1})
        ops = PosixBoundary()
        ops.nodes[10]['stat'] = b'10 invalid\n'
        with self.reader(ops) as reader:
            ledger = collect_inventory(reader, 10, [8, 64, 700])
        self.assertEqual(ledger['rows'][0]['error']['errno'], errno.EPROTO)

    def test_missing_openat_capability_has_no_fallback(self):
        """没有目录相对打开能力时不走字符串路径兜底，也不触碰调用者fd。"""
        ops = PosixBoundary()
        ops.O_DIRECTORY = None
        with self.assertRaisesRegex(NotImplementedError, '^anchored_proc_unavailable$'):
            self.reader(ops)
        self.assertEqual(set(ops.handles), {1})

    def test_closed_reader_and_invalid_pid_rejected(self):
        """已关闭对象不能因fd复用再访问其他资源；PID不允许路径字符或布尔值。"""
        ops = PosixBoundary()
        reader = self.reader(ops)
        for pid in (True, '../10', 0):
            with self.assertRaises(ValueError):
                reader.open_process(pid)
        reader.close()
        reader.close()
        with self.assertRaises(OSError):
            reader.enumerate_pids()
        self.assertEqual(set(ops.handles), {1})

    def test_invalid_mapping_range_and_offset_fail(self):
        """损坏的地址区间或偏移不能因设备/inode可解析就被接受。"""
        for line in (b'2000-1000 r-xp 0000 08:40 700\n',
                     b'1000-2000 r-xp garbage 08:40 700\n'):
            with self.subTest(line=line):
                ops = PosixBoundary()
                ops.nodes[10]['maps'] = line
                with self.reader(ops) as reader:
                    ledger = collect_inventory(reader, 10, [8, 64, 700])
                self.assertIsNotNone(ledger['rows'][0]['error'], 'malformed maps must fail closed')
                self.assertEqual(ledger['rows'][0]['error']['errno'], errno.EPROTO)
                self.assertEqual(set(ops.handles), {1})

    def test_exit_during_read_preserves_stage_and_closes_handles(self):
        """读取已打开文件时进程消失仍保持原errno/阶段，不换PID路径继续尝试。"""
        ops = PosixBoundary()
        original = ops.read

        def vanished(fd, size):
            """仅在maps内容边界触发ESRCH；stat正常，实际异常传播/清理走适配器。"""
            if b'r-xp' in ops.handles[fd].get('data', b''):
                raise ProcessLookupError(errno.ESRCH, 'synthetic')
            return original(fd, size)

        ops.read = vanished
        with self.reader(ops) as reader:
            ledger = collect_inventory(reader, 10, [8, 64, 700])
        self.assertEqual(ledger['rows'][0]['error'], {'stage': 'maps', 'errno': errno.ESRCH})
        self.assertEqual(set(ops.handles), {1})


if __name__ == '__main__':
    unittest.main()
