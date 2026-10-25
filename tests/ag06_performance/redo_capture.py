"""AG06 redo 诊断的探针定义与有界收尾；只经注入接口观察自有 trace，不访问业务或模型。

本模块不提供启动器，也不分配采样额度。真实接入仍须重新冻结、核对目标隔离；
停后整窗验证不通过就保留失败，不能裁剪尾部或重开窗口来获得通过。
"""
from collections import defaultdict
import hashlib
import struct

# 偏移仅适用于已有证据的这一份 ELF；升级、重编译或改动均须重新证明。
ELF_SHA = '68448e92ddf9b474ae930086cac745a67a0bd420eb28510dbb747c2a2c11ad16'
MAX_WINDOW_SECONDS = 20.0
MAX_DRAIN_SECONDS = 1.0
MAX_DRAIN_READS = 20


def require(condition, reason):
    """不满足契约时抛出稳定 ValueError 原因码，避免任何异常都被测试当成功。"""
    if not condition:
        raise ValueError(reason)


def outer_definitions(binary):
    """验证固定 ELF 后返回外层前后两个入口探针及证明；不执行目标文件。

    外层表示组提交路径中的刷新回调遍历调用，非公开包装函数入口。
    调用后的地址位于函数中段，必须使用 p 探针，不能用 r 等到整个函数返回。
    """
    require(hashlib.sha256(binary).hexdigest() == ELF_SHA, 'unexpected_binary')
    header = struct.unpack_from('<16sHHIQQQIHHHHHH', binary)
    segments = [struct.unpack_from('<IIQQQQQQ', binary, header[5] + i * header[9])
                for i in range(header[10])]

    def offset(address):
        """只接受唯一可执行加载段内地址，按文件偏移而非虚拟地址注册探针。"""
        matches = [p for p in segments if p[0] == 1 and p[1] & 1
                   and p[3] <= address < p[3] + p[5]]
        require(len(matches) == 1, 'executable_mapping')
        return matches[0][2] + address - matches[0][3]

    def checked(address, expected):
        """匹配已解码完整指令，拒绝入口位于半条指令或摘要对应关系错误。"""
        value = bytes.fromhex(expected)
        require(binary[offset(address):offset(address) + len(value)] == value, 'callsite_bytes')
        return value

    # 与公开包装核对相同回调地址、插件类型/标志及相同遍历目标；真实路径常量为true。
    old_lea = checked(0xcdce73, '488d052630feff')
    new_lea = checked(0x132967f, '488d051a6899ff')
    callback_old = 0xcdce7a + struct.unpack_from('<i', old_lea, 3)[0]
    callback_new = 0x1329686 + struct.unpack_from('<i', new_lea, 3)[0]
    require(callback_old == callback_new == 0xcbfea0, 'callback_mismatch')
    checked(0x1329670, '488d75c04c8d4590b90800000031ff')
    checked(0x1329686, 'ba01000000c645900148c745c800000000488945c0')
    old_call = checked(0xcdce86, 'e8b53bdeff')
    new_call = checked(0x132969b, 'e8a07379ff')
    target_old = 0xcdce8b + struct.unpack_from('<i', old_call, 1)[0]
    target_new = 0x13296a0 + struct.unpack_from('<i', new_call, 1)[0]
    require(target_old == target_new == 0xac0a40, 'call_target_mismatch')
    checked(0x13296a0, 'e8ab6b0200')
    definitions = [('p', 'outer_enter', offset(0x132969b), ''),
                   ('p', 'outer_return', offset(0x13296a0), '')]
    return definitions, {'binary_sha256': ELF_SHA, 'callback': callback_new,
                         'call_target': target_new, 'definitions': definitions,
                         'scope': 'group_commit_engine_flush_callsite', 'runtime_verified': False}


def window_state(rows, functions_on):
    """核对全窗结构并返回未闭合项；格式/嵌套错误直接拒绝，缺尾仅允许继续排空。

    输入为严格解析器生成的完整事件序列；它不替代线程身份、fd代次、LSN因果或丢失检查。
    每个 buffer 和 internal 都必须在同线程的外层内；不能要求五请求等于五leader。
    """
    stacks, pending_io, pending_flush = defaultdict(list), {}, {}
    counts, last = defaultdict(int), {}
    for row in rows:
        event, tid = row['event'], row['tid']
        if event.startswith('sched_'):
            continue
        require(row['time'] >= last.get(tid, 0), 'time_reversed')
        last[tid] = row['time']
        if event in ('outer_enter', 'buffer_enter', 'internal_enter'):
            require(functions_on, 'functions_not_disabled')
            name = event[:-6]
            expected = {'outer': [], 'buffer': ['outer'], 'internal': ['outer', 'buffer']}[name]
            require(stacks[tid] == expected, 'outer_coverage' if name != 'outer' else 'nested_outer')
            stacks[tid].append(name)
            counts[name] += 1
        elif event in ('outer_return', 'buffer_return', 'internal_return'):
            require(functions_on, 'functions_not_disabled')
            require(bool(stacks[tid]) and stacks[tid][-1] == event[:-7], 'return_order')
            stacks[tid].pop()
        elif event.startswith('sys_enter_'):
            require(event in ('sys_enter_fsync', 'sys_enter_fdatasync', 'sys_enter_close'), 'unknown_event')
            require(tid not in pending_io, 'nested_syscall')
            pending_io[tid] = event
        elif event.startswith('sys_exit_'):
            require(event in ('sys_exit_fsync', 'sys_exit_fdatasync', 'sys_exit_close'), 'unknown_event')
            # 延续旧格式契约：开窗之前的close不提供fd归属，不计作同步证明。
            if event == 'sys_exit_close' and tid not in pending_io:
                continue
            require(tid in pending_io, 'missing_io_enter')
            require(pending_io.pop(tid).replace('enter', 'exit') == event, 'io_order')
            require(row['fields']['ret'] == 0, 'syscall_failed')
        elif event == 'flush_before':
            require(functions_on, 'functions_not_disabled')
            require(tid not in pending_flush, 'nested_flush')
            pending_flush[tid] = row['fields']
        elif event == 'flush_published':
            require(functions_on, 'functions_not_disabled')
            require(tid in pending_flush, 'missing_flush_before')
            require(pending_flush.pop(tid) == row['fields'], 'progress_registers_changed')
        else:
            raise ValueError('unknown_event')
    pending = sum(len(s) for s in stacks.values()) + len(pending_io) + len(pending_flush)
    covered = not functions_on or all(counts[name] > 0 for name in ('outer', 'buffer', 'internal'))
    return {'pending': pending, 'covered': covered, 'closed': pending == 0, 'counts': dict(counts)}


def close_window(read_rows, stop, now, sleep, started, functions_on, aborted):
    """业务结束后有限排空并停后整窗重核；回调只允许读取/关闭同一自有 trace。

    最多20次排空观察和一次最终读取、排空最多1秒，且均包含在原20秒窗口。
    任何异常均调用一次stop；停后竞态失败不重开、不重试或删除事件。返回完整最终行和记录。
    """
    stopped = False
    reads = 0
    previous = []
    deadline = min(started + MAX_WINDOW_SECONDS, now() + MAX_DRAIN_SECONDS)

    def stop_once():
        """即使后续核对失败，也只发送一次停录动作；调用异常交由采集器最终清理处理。"""
        nonlocal stopped
        if not stopped:
            stopped = True
            stop()

    def check_time():
        """读取可能耗时，读前读后都检查预算；终止优先于尝试排空。"""
        require(not aborted(), 'capture_aborted')
        require(now() < deadline, 'drain_deadline')

    try:
        for _ in range(MAX_DRAIN_READS):
            check_time()
            rows = read_rows()
            reads += 1
            check_time()
            require(rows[:len(previous)] == previous, 'trace_prefix_changed')
            previous = rows
            state = window_state(rows, functions_on)
            if state['closed']:
                require(state['covered'], 'missing_outer_coverage')
                stop_once()
                final = read_rows()
                check_time()
                require(final[:len(rows)] == rows, 'trace_prefix_changed')
                closed = window_state(final, functions_on)
                require(closed['closed'] and closed['covered'], 'stop_race_incomplete')
                return final, {'status': 'closed', 'drain_reads': reads, 'final_reads': 1,
                               'atomic_stop_claimed': False, 'reopened': False}
            # 同一原窗只读排空，不发送业务；暂停不突破剩余时间。
            sleep(min(.05, max(0, deadline - now())))
        raise ValueError('drain_read_limit')
    finally:
        stop_once()


def finish_trace(instance, parse, now, sleep, started, functions_on, aborted, save_raw):
    """采集器的文件接口：保存每次读到的完整原文后解析，失败也保留最后原始证据。

    instance必须是调用方已隔离的本任务实例；只读trace、写本实例tracing_on，
    单次读取最多32MiB加一个哨兵字节，超限先保存证据再拒绝，不在此处设置新缓冲。
    """
    def read_rows():
        """有界读取避免read_bytes在异常大文件时先耗尽内存；不改变行内容或顺序。"""
        with (instance / 'trace').open('rb') as stream:
            raw = stream.read(32 * 1024 * 1024 + 1)
        save_raw(raw)
        require(len(raw) <= 32 * 1024 * 1024, 'raw_limit')
        return parse(raw.decode('utf-8'))

    def stop():
        """仅关闭调用方明确传入的自有实例，不调用全局trace开关。"""
        (instance / 'tracing_on').write_text('0', encoding='ascii')

    return close_window(read_rows, stop, now, sleep, started, functions_on, aborted)
