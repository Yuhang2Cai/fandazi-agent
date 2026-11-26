"""AG06 E8KO 内核观察接口前置：构造固定申请，不附着或启用任何观察源。

仅供受限一次性 Linux 助手使用。系统调用与关闭适配器由调用者注入，
便于离线核对实际 ABI；本模块导入不读取文件、不访问内核或业务服务。
接口可申请不代表覆盖所有映射者，更不产生真实探针安装许可。
"""
import ctypes
import errno
import struct


# 绑定已经核对的内核 notes 原始字节，不能用运行时新值覆盖冻结身份。
NOTES_SHA256 = 'd6d44cecd0bf437bb482e17bb67fffc7c1cd7b3d41daad805fd1b6fc82be2179'


def validate_environment(env):
    """验证助手环境字典；不符合固定隔离条件抛 ValueError，无副作用。"""
    expected = dict(system='Linux', machine='x86_64', uid=65534,
                    CapEff='0000000000000000', CapPrm='0000000000000000',
                    CapBnd='0000000000000000', NoNewPrivs='1', Seccomp='2',
                    notes_sha256=NOTES_SHA256)
    # 先检查全部条件，调用方只能在此返回后执行两个接口申请。
    for key, value in expected.items():
        if env.get(key) != value:
            raise ValueError('environment_gate:' + key)


def _outcome(fd, error):
    """区分权限拒绝、接口缺失与输入错误，避免把参数错误伪装成环境结论。"""
    if fd >= 0:
        return 'opened'
    if error in (errno.EPERM, errno.EACCES):
        return 'permission_denied'
    if error == errno.ENOSYS:
        return 'unavailable_in_environment'
    if error in (errno.EINVAL, errno.E2BIG):
        return 'invalid_request'
    return 'other_failure'


def run_preflight(syscall, close):
    """最多两次固定申请并立即释放；返回分项结果，清理异常原样传播。

    syscall 接收 x86_64 系统调用号及参数，返回 (fd, errno)；close 仅关闭
    本次成功得到的 fd。调用者须先完成 validate_environment；不接受外部
    PID、inode、事件编号或附着地址，因此无法用此入口安装真实探针。
    """
    # 规范化固定 perf 参数：64字节原始ABI，禁用且不继承，当前线程、不绑定CPU。
    perf_bytes = struct.pack('<IIQQQQQ', 1, 64, 9, 0, 0, 0, 97) + bytes(16)
    perf = ctypes.create_string_buffer(perf_bytes, 64)
    results = []
    fd, error = syscall(298, ctypes.addressof(perf), 0, -1, -1, 8)
    row = dict(interface='perf_disabled_dummy', fd=fd, errno=error,
               outcome=_outcome(fd, error), closed=False)
    results.append(row)
    if fd >= 0:
        # 事件从未启用；释放失败不得继续下一申请，防止丢失资源责任。
        close(fd)
        row['closed'] = True

    # 构造仅返回0的TRACEPOINT程序，但绝不附着。保持缓冲区活到syscall返回。
    insns = ctypes.create_string_buffer(bytes.fromhex('b7000000000000009500000000000000'), 16)
    license_buffer = ctypes.create_string_buffer(b'GPL\0', 4)
    log = ctypes.create_string_buffer(4096)
    attr = bytearray(72)
    struct.pack_into('<IIQQIIQ', attr, 0, 5, 2, ctypes.addressof(insns),
                     ctypes.addressof(license_buffer), 1, 4096, ctypes.addressof(log))
    bpf = ctypes.create_string_buffer(bytes(attr), 72)
    fd, error = syscall(321, 5, ctypes.addressof(bpf), 72)
    row = dict(interface='bpf_unattached_tracepoint_program', fd=fd, errno=error,
               outcome=_outcome(fd, error), closed=False,
               verifier_log=log.value.decode('utf-8', 'replace'))
    results.append(row)
    if fd >= 0:
        close(fd)
        row['closed'] = True

    # 结果只能回答接口申请问题；任何成功都不能解锁连续来源或真实安装。
    return dict(results=results, syscall_attempts=len(results),
                interfaces_available=all(r['outcome'] == 'opened' for r in results),
                continuous_source_verified=False, all_mappers_verified=False,
                live_install_allowed=False, attach_calls=0, event_triggers=0)
