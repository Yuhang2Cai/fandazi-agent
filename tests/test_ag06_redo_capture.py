"""采集收尾和外层覆盖的离线行为测试；时钟/trace文件为外部边界，不执行容器或业务。"""
import copy
from pathlib import Path
import tempfile
import unittest
from tests.ag06_performance.redo_capture import close_window, finish_trace, outer_definitions, window_state


def complete_rows():
    """一位组提交leader、一次后台同步；五请求不要求五个外层，防止错误计数契约。"""
    names = [(1, 'outer_enter'), (1, 'buffer_enter'), (1, 'internal_enter'),
             (2, 'flush_before'), (2, 'sys_enter_fsync'), (2, 'sys_exit_fsync'),
             (2, 'flush_published'), (1, 'internal_return'), (1, 'buffer_return'), (1, 'outer_return')]
    return [{'tid': tid, 'time': i + 1, 'event': event, 'fields': {'ret': 0}}
            for i, (tid, event) in enumerate(names)]


class TraceBoundary:
    """可控外部trace/时钟边界：不伪造实现返回值，只按给定序列交付事件与时间。"""
    def __init__(self, frames):
        self.frames = frames
        self.reads = self.stops = 0
        self.seconds = 0.0

    def read(self):
        """按发生顺序暴露事件，末帧持续可见，用于复现挂起的后台同步。"""
        frame = self.frames[min(self.reads, len(self.frames) - 1)]
        self.reads += 1
        return copy.deepcopy(frame)

    def stop(self):
        """记录控制接口调用次数，用于确认失败不会重开或重复停录。"""
        self.stops += 1

    def now(self):
        """返回单调模拟时间，不读取真实宿主时间。"""
        return self.seconds

    def sleep(self, seconds):
        """推进外部时钟，避免测试产生真实等待。"""
        self.seconds += seconds

    def run(self, **kwargs):
        """直接调用真实收尾逻辑，只替换不可在本轮触碰的外部trace接口。"""
        return close_window(self.read, self.stop, self.now, self.sleep, 0, True, lambda: False, **kwargs)


class CaptureTests(unittest.TestCase):
    """所有坏输入按稳定原因断言；任何环境错误不得冒充指定失败。"""
    def test_drain_waits_for_publish_and_returns_whole_trace(self):
        """未结束的fsync先保持录制，闭合后仅停一次且原文事件无删减。"""
        rows = complete_rows()
        io = TraceBoundary([rows[:5], rows, rows])
        final, report = io.run()
        self.assertEqual(final, rows)
        self.assertEqual((report['drain_reads'], io.stops), (2, 1))
        self.assertFalse(report['atomic_stop_claimed'])

    def test_missing_outer_is_rejected(self):
        """旧分析器会接受没有外层的完整内部调用，新规则必须拒绝。"""
        rows = [r for r in complete_rows() if not r['event'].startswith('outer')]
        with self.assertRaisesRegex(ValueError, '^outer_coverage$'):
            window_state(rows, True)

    def test_internal_requires_buffer_in_same_thread(self):
        """不同线程的外层或缺buffer不能覆盖当前内部等待。"""
        for mutation in ('thread', 'buffer'):
            rows = complete_rows()
            if mutation == 'thread':
                rows[2]['tid'] = 3
            else:
                rows.pop(1)
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, '^outer_coverage$'):
                window_state(rows, True)

    def test_stop_race_retains_failure_and_never_reopens(self):
        """检查完成到停止之间的新刷新会被最终重读拒绝，不靠裁尾或重新开窗修复。"""
        rows = complete_rows()
        tail = rows + [{'tid': 2, 'time': 11, 'event': 'flush_before', 'fields': {'ret': 0}}]
        io = TraceBoundary([rows, tail])
        with self.assertRaisesRegex(ValueError, '^stop_race_incomplete$'):
            io.run()
        self.assertEqual((io.reads, io.stops), (2, 1))

    def test_permanent_pending_has_finite_limit(self):
        """持续同步不允许无限排空或触发业务补样。"""
        io = TraceBoundary([complete_rows()[:5]])
        with self.assertRaisesRegex(ValueError, '^drain_read_limit$'):
            io.run()
        self.assertEqual((io.reads, io.stops), (20, 1))
        self.assertLessEqual(io.seconds, 1.000000001)

    def test_original_twenty_second_window_not_extended(self):
        """排空计入原20秒，不在业务完成后重新计20秒。"""
        io = TraceBoundary([complete_rows()[:5]])
        io.seconds = 19.99
        with self.assertRaisesRegex(ValueError, '^drain_deadline$'):
            io.run()
        self.assertEqual(io.stops, 1)
        self.assertLessEqual(io.seconds, 20)

    def test_read_cost_and_abort_count_toward_deadline(self):
        """读取本身耗时或协调器已中止均失败，不能因事件闭合越过时间预算。"""
        io = TraceBoundary([complete_rows()])
        def slow_read():
            """模拟外部读取耗时，真实状态机仍执行前后时间核对。"""
            io.seconds = 2
            return io.read()
        with self.assertRaisesRegex(ValueError, '^drain_deadline$'):
            close_window(slow_read, io.stop, io.now, io.sleep, 0, True, lambda: False)
        self.assertEqual(io.stops, 1)
        other = TraceBoundary([])
        with self.assertRaisesRegex(ValueError, '^capture_aborted$'):
            close_window(other.read, other.stop, other.now, other.sleep, 0, True, lambda: True)
        self.assertEqual((other.reads, other.stops), (0, 1))

    def test_truncated_or_changed_prefix_rejected(self):
        """缓冲回卷不能被当新窗口，同一前缀丢失后不恢复成功。"""
        rows = complete_rows()
        io = TraceBoundary([rows[:5], rows[1:]])
        with self.assertRaisesRegex(ValueError, '^trace_prefix_changed$'):
            io.run()
        self.assertEqual(io.stops, 1)

    def test_functions_off_keeps_io_closure(self):
        """关函数组仍要求同步完整，且出现任何函数事件立即拒绝。"""
        rows = [r for r in complete_rows() if r['event'].startswith('sys_')]
        io = TraceBoundary([rows[:1], rows, rows])
        final, report = close_window(io.read, io.stop, io.now, io.sleep, 0, False, lambda: False)
        self.assertEqual(final, rows)
        with self.assertRaisesRegex(ValueError, '^functions_not_disabled$'):
            window_state(complete_rows(), False)

    def test_missing_functions_unknown_event_bad_order(self):
        """格式或覆盖错误不是可等待尾部，避免重复观察掩盖错误。"""
        for event, reason in [('outer_return', 'return_order'), ('mystery', 'unknown_event')]:
            with self.subTest(event=event), self.assertRaisesRegex(ValueError, '^' + reason + '$'):
                window_state([{'tid': 1, 'time': 1, 'event': event, 'fields': {}}], True)
        with self.assertRaisesRegex(ValueError, '^missing_outer_coverage$'):
            TraceBoundary([[]]).run()

    def test_fsync_error_and_progress_mismatch(self):
        """同步失败和进度参数变化均不能靠外层完整通过。"""
        for index, reason in [(5, 'syscall_failed'), (6, 'progress_registers_changed')]:
            rows = complete_rows()
            rows[index]['fields']['ret'] = 1
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, '^' + reason + '$'):
                window_state(rows, True)

    def test_file_adapter_preserves_bad_raw_and_stops(self):
        """真实文件接口先保存原文；严格解析失败后仍关闭同一实例。"""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / 'trace').write_bytes(b'broken')
            (root / 'tracing_on').write_text('1')
            saved = []
            def reject(raw):
                """外部严格解析器拒绝原文；验证保存/停录边界而非假通过值。"""
                raise ValueError('unparsed_line')
            with self.assertRaisesRegex(ValueError, '^unparsed_line$'):
                finish_trace(root, reject, lambda: 0, lambda _: None, 0, True, lambda: False, saved.append)
            self.assertEqual(saved, [b'broken'])
            self.assertEqual((root / 'tracing_on').read_text(), '0')

    def test_wrong_binary_rejected_before_definition(self):
        """未知ELF不能沿用旧偏移，更不能按预期结果重签摘要。"""
        with self.assertRaisesRegex(ValueError, '^unexpected_binary$'):
            outer_definitions(b'unknown')


if __name__ == '__main__':
    unittest.main()
