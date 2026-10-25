"""AG06一次性自有合成目标后端；仅供零业务诊断，不授予真实探针安装权限。

原生适配器会不可逆地限制当前Linux进程，因此调用方必须使用专属短命助手。
封印和自身系统调用过滤不能证明宿主特权进程、全局扫描或连续观察源隔离。
"""
import ctypes
import hashlib
import os
import platform


def filter_program():
    """返回x86_64自身过滤指令；禁用派生、描述符转发及可绕行的替代ABI。"""
    # 先限定体系结构和调用编号编码，避免相同编号在其他ABI下改变含义。
    denied = 0x50001
    program = [(0x20, 0, 0, 4), (0x15, 1, 0, 0xc000003e),
               (0x06, 0, 0, denied), (0x20, 0, 0, 0),
               (0x45, 0, 1, 0x40000000), (0x06, 0, 0, denied)]
    # 同时禁止io_uring及再次prctl，不能借替代提交方式转发句柄或恢复dumpable。
    for number in (46, 56, 57, 58, 59, 101, 157, 307, 310, 311, 322, 425, 426, 427, 435):
        program.extend([(0x15, 0, 1, number), (0x06, 0, 0, denied)])
    program.append((0x06, 0, 0, 0x7fff0000))
    return program


class LinuxOwnerOps:
    """只操作当前进程及本类新建fd；不接收外部PID或现成目标路径。"""
    def __init__(self, *, allow_irreversible_self_restriction=False):
        """显式选择不可逆限制；平台或授权不符时不产生系统状态变更。"""
        if not allow_irreversible_self_restriction:
            raise ValueError('explicit_self_restriction_required')
        if platform.system() != 'Linux' or platform.machine() != 'x86_64':
            raise ValueError('unsupported_platform')
        import fcntl
        import mmap
        self.fcntl, self.mmap = fcntl, mmap
        self.pid = os.getpid()

    def owner_pid(self):
        """读取实际调用进程，防止继承的对象冒充原所有者。"""
        return os.getpid()

    def restrict_self(self):
        """检查单线程、无能力权限后限制自身；失败必须退出一次性助手。"""
        if os.getpid() != self.pid or len(os.listdir('/proc/self/task')) != 1:
            raise ValueError('owner_or_thread_mismatch')
        with open('/proc/self/status', encoding='ascii') as stream:
            fields = dict(line.split(':', 1) for line in stream if ':' in line)
        if int(fields['CapEff'].strip(), 16) != 0:
            raise ValueError('capabilities_present')
        # 内核复制过滤程序；ctypes结构只在安装调用期间保持有效即可。
        class Instruction(ctypes.Structure):
            """与内核sock_filter布局一致的经典BPF指令。"""
            _fields_ = [('code', ctypes.c_ushort), ('jt', ctypes.c_ubyte),
                        ('jf', ctypes.c_ubyte), ('k', ctypes.c_uint)]
        class Program(ctypes.Structure):
            """保存指令长度和地址，不改变任何全局追踪源。"""
            _fields_ = [('length', ctypes.c_ushort), ('instructions', ctypes.POINTER(Instruction))]
        libc = ctypes.CDLL(None, use_errno=True)
        libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p,
                              ctypes.c_ulong, ctypes.c_ulong]
        libc.prctl.restype = ctypes.c_int
        def prctl(option, value=0, pointer=None):
            """封装明确的五参数调用，保留内核errno供报告定位。"""
            result = libc.prctl(option, value, pointer, 0, 0)
            if result < 0: raise OSError(ctypes.get_errno(), 'prctl_failed')
            return result
        prctl(4, 0)
        prctl(38, 1)
        if prctl(3) != 0 or prctl(39) != 1:
            raise ValueError('self_restriction_readback_failed')
        instructions = (Instruction * len(filter_program()))(*[Instruction(*row) for row in filter_program()])
        program = Program(len(instructions), instructions)
        prctl(22, 2, ctypes.byref(program))

    def create(self):
        """创建新的可封印匿名文件；内容不是可执行程序，也不会被调用。"""
        return os.memfd_create('ag06-owned-synthetic', 0x13)

    def inheritable(self, fd):
        """核对CLOEXEC，不能用预期创建参数代替实际句柄状态。"""
        return os.get_inheritable(fd)

    def identity(self, fd):
        """返回实际设备、inode与字节数，供封印前后核对。"""
        info = os.fstat(fd)
        return (info.st_dev, info.st_ino, info.st_size)

    def write(self, fd, data):
        """写入合成内容，返回实际进度；短写由上层补齐。"""
        return os.write(fd, data)

    def seal(self, fd):
        """一次加入禁止写入、缩小、增长和进一步修改封印的约束。"""
        self.fcntl.fcntl(fd, self.fcntl.F_ADD_SEALS, 15)

    def get_seals(self, fd):
        """回读内核封印，不根据安装调用成功推断全部生效。"""
        return self.fcntl.fcntl(fd, self.fcntl.F_GET_SEALS)

    def read(self, fd, size):
        """从起点回读已封印内容，不依赖写入后的文件偏移。"""
        return os.pread(fd, size, 0)

    def map_rx(self, fd, size):
        """建立自有只读可执行映射用于机制核查，禁止执行其中内容。"""
        return self.mmap.mmap(fd, size, flags=self.mmap.MAP_PRIVATE,
                              prot=self.mmap.PROT_READ | self.mmap.PROT_EXEC)

    def close_fd(self, fd):
        """只关闭后端创建的描述符；调用者负责结束不可逆受限进程。"""
        os.close(fd)


class OwnedTarget:
    """按限制、创建、封印、回读、映射顺序管理一个自有目标的生命周期。"""
    def __init__(self, ops, payload):
        """接收OS适配器和1至4096字节合成内容，失败清理已取得资源。"""
        if type(payload) is not bytes or not 1 <= len(payload) <= 4096:
            raise ValueError('invalid_payload')
        self.ops, self.owner = ops, ops.owner_pid()
        self._fd, self._mapping, self._closed = None, None, False
        try:
            # 所有不可逆限制都先于创建目标，避免出现先泄漏句柄后补限制的窗口。
            ops.restrict_self()
            self._fd = ops.create()
            initial = ops.identity(self._fd)
            if ops.inheritable(self._fd) or initial[2] != 0:
                raise ValueError('unexpected_initial_target')
            written = 0
            while written < len(payload):
                count = ops.write(self._fd, payload[written:])
                if not 0 < count <= len(payload) - written:
                    raise ValueError('invalid_write_progress')
                written += count
            # 只有内核封印、身份和内容均一致，才允许建立自有映射。
            ops.seal(self._fd)
            identity = ops.identity(self._fd)
            if ops.get_seals(self._fd) != 15 or identity != (*initial[:2], len(payload)):
                raise ValueError('seal_or_identity_mismatch')
            if ops.read(self._fd, len(payload)) != payload:
                raise ValueError('payload_readback_mismatch')
            self._mapping = ops.map_rx(self._fd, len(payload))
            self._receipt = dict(identity=identity, sha256=hashlib.sha256(payload).hexdigest(),
                                 seals=15, live_install_allowed=False)
        except BaseException:
            self.close()
            raise

    def _check_owner(self):
        """跨进程复用必须拒绝；数字fd相同不能证明资源所有权。"""
        if self.ops.owner_pid() != self.owner: raise ValueError('owner_changed')

    def receipt(self):
        """返回不含可用fd的机制证据；关闭后不再提供可误用的活跃凭据。"""
        self._check_owner()
        if self._closed: raise ValueError('target_closed')
        return dict(self._receipt)

    def close(self):
        """先解除映射再关闭自有fd；映射清理报错也必须尝试关闭fd。"""
        self._check_owner()
        if self._closed: return
        self._closed = True
        try:
            if self._mapping is not None: self._mapping.close()
        finally:
            if self._fd is not None: self.ops.close_fd(self._fd)

    def __enter__(self):
        """进入已构造目标的上下文，不重复创建或施加限制。"""
        self._check_owner()
        if self._closed: raise ValueError('target_closed')
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        """无论调用者成功或失败都清理；原异常不转成成功。"""
        self.close()
