"""AG06真实proc目录句柄读取适配器；只读，不能启动观察器、探针或业务。

调用方提供已核实根视图/挂载的目录fd及设备/inode，适配器复制并拥有副本。
Linux默认使用os的目录相对调用；测试可注入系统调用边界，不能据此声明内核实测。
根命名空间及全窗口隔离由外部门控负责，本模块仅保证读取流程不退回数字PID路径。
"""
import errno
import os
import re
import stat

# 限制单个证据文件的读取量；超限必须记失败，不能截断后冒充完整EOF。
STAT_LIMIT = 65536
MAPS_LIMIT = 8 * 1024 * 1024


class ProcReader:
    """持有一个根proc目录副本，枚举PID并创建稳定子目录句柄；须close或使用with。"""
    def __init__(self, root_fd, expected_root, *, ops=os, maps_limit=MAPS_LIMIT):
        """核能力后复制根fd并校验目录身份；失败关闭副本，不关闭调用者原fd。"""
        flags = [getattr(ops, name, None) for name in ('O_DIRECTORY', 'O_NOFOLLOW', 'O_CLOEXEC')]
        if any(type(flag) is not int for flag in flags) or (
                ops is os and (os.open not in os.supports_dir_fd or os.listdir not in os.supports_fd)):
            raise NotImplementedError('anchored_proc_unavailable')
        if type(maps_limit) is not int or not 0 < maps_limit <= MAPS_LIMIT:
            raise ValueError('maps_limit')
        self.ops, self.maps_limit, self.fd = ops, maps_limit, None
        self.file_flags = ops.O_RDONLY | ops.O_NOFOLLOW | ops.O_CLOEXEC
        self.dir_flags = self.file_flags | ops.O_DIRECTORY
        self.fd = ops.dup(root_fd)
        try:
            value = ops.fstat(self.fd)
            if not stat.S_ISDIR(value.st_mode) or (value.st_dev, value.st_ino) != tuple(expected_root):
                raise ValueError('root_anchor')
        except BaseException:
            self.close()
            raise

    def _live(self):
        """已关闭对象不得继续操作可能已被复用的数字fd。"""
        if self.fd is None:
            raise OSError(errno.EBADF, 'closed_proc_root')

    def enumerate_pids(self):
        """从已打开根目录枚举规范ASCII PID；不重开路径，不检查其他进程业务内容。"""
        self._live()
        return sorted(int(name) for name in self.ops.listdir(self.fd)
                      if re.fullmatch(r'[1-9][0-9]*', name))

    def open_process(self, pid):
        """只通过根fd相对打开规范PID目录；O_NOFOLLOW拒绝路径被替换成符号链接。"""
        self._live()
        if type(pid) is not int or pid <= 0:
            raise ValueError('pid')
        fd = self.ops.open(str(pid), self.dir_flags, dir_fd=self.fd)
        try:
            return _Process(self.ops, fd, pid, self.file_flags, self.maps_limit)
        except BaseException:
            self.ops.close(fd)
            raise

    def close(self):
        """仅释放根目录副本，幂等；已经交给调用方的子句柄由其单独释放。"""
        if self.fd is not None:
            fd, self.fd = self.fd, None
            self.ops.close(fd)

    def __enter__(self):
        """进入显式自有句柄作用域；不自动扫描。"""
        self._live()
        return self

    def __exit__(self, *exc):
        """成功和异常退出都释放自有根句柄，异常原样传播。"""
        self.close()


class _Process:
    """绑定一个已打开PID目录对象，全部文件读取相对该句柄进行。"""
    def __init__(self, ops, fd, pid, flags, maps_limit):
        """固定目录身份；不声称该句柄能阻止进程退出、exec或PID复用。"""
        value = ops.fstat(fd)
        if not stat.S_ISDIR(value.st_mode):
            raise OSError(errno.ENOTDIR, 'proc_directory')
        self.ops, self.fd, self.pid = ops, fd, pid
        self.flags, self.maps_limit = flags, maps_limit
        self.anchor = (value.st_dev, value.st_ino)

    def _check(self):
        """再次核对自有句柄仍是原目录；fd关闭或错误复用均拒绝。"""
        if self.fd is None:
            raise OSError(errno.EBADF, 'closed_proc_process')
        value = self.ops.fstat(self.fd)
        if not stat.S_ISDIR(value.st_mode) or (value.st_dev, value.st_ino) != self.anchor:
            raise OSError(errno.ESTALE, 'proc_anchor_changed')

    def _read(self, name, limit):
        """有界读取到真实EOF；短读继续，超限/非普通文件拒绝，所有出口关闭文件fd。"""
        self._check()
        fd = self.ops.open(name, self.flags, dir_fd=self.fd)
        try:
            if not stat.S_ISREG(self.ops.fstat(fd).st_mode):
                raise OSError(errno.EPROTO, 'proc_file_type')
            data = bytearray()
            while True:
                chunk = self.ops.read(fd, min(65536, limit + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > limit:
                    raise OSError(errno.EFBIG, 'proc_read_limit')
            self._check()
            return bytes(data)
        finally:
            self.ops.close(fd)

    def identity(self):
        """解析stat末右括号后的字段，返回PID/启动tick/目录锚；不输出进程名。"""
        raw = self._read('stat', STAT_LIMIT)
        try:
            # comm可含空格和括号，只在最后右括号之后定位第三字段及第二十二字段。
            left, right = raw.index(b'('), raw.rindex(b')')
            pid = int(raw[:left].strip())
            fields = raw[right + 1:].split()
            tick = int(fields[19])
            if pid != self.pid or tick <= 0 or len(fields[0]) != 1:
                raise ValueError('stat_identity')
        except (ValueError, IndexError) as exc:
            raise OSError(errno.EPROTO, 'proc_stat_format') from exc
        return {'pid': pid, 'start_ticks': tick,
                'anchor': f'{self.anchor[0]}:{self.anchor[1]}'}

    def read_maps(self):
        """逐行严格解析maps设备/inode；坏行不跳过，完整读取后才返回eof=True。"""
        raw = self._read('maps', self.maps_limit)
        files = []
        try:
            if raw and not raw.endswith(b'\n'):
                raise ValueError('maps_line_incomplete')
            for line in raw.splitlines():
                # 只保留识别映射所需字段，文件路径和其他进程敏感文本不写入证据。
                fields = line.split(maxsplit=5)
                if len(fields) < 5 or not re.fullmatch(rb'[0-9a-fA-F]+-[0-9a-fA-F]+', fields[0]):
                    raise ValueError('maps_fields')
                start, end = (int(value, 16) for value in fields[0].split(b'-'))
                if start >= end or not re.fullmatch(rb'[0-9a-fA-F]+', fields[2]):
                    raise ValueError('maps_range_offset')
                if not re.fullmatch(rb'[r-][w-][x-][ps]', fields[1]):
                    raise ValueError('maps_permissions')
                device = fields[3].split(b':')
                if len(device) != 2 or any(not re.fullmatch(rb'[0-9a-fA-F]+', v) for v in device):
                    raise ValueError('maps_device')
                if not re.fullmatch(rb'[0-9]+', fields[4]):
                    raise ValueError('maps_inode')
                files.append([int(device[0], 16), int(device[1], 16), int(fields[4])])
        except (ValueError, IndexError) as exc:
            raise OSError(errno.EPROTO, 'proc_maps_format') from exc
        return {'eof': True, 'files': files}

    def close(self):
        """仅关闭本对象拥有的PID目录fd；先清空引用，防止后续误用已回收编号。"""
        if self.fd is not None:
            fd, self.fd = self.fd, None
            self.ops.close(fd)
