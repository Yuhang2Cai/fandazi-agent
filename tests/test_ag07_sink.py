"""AG07有界输出验证：真实文件、轮换及关闭，故障只作用于自有临时目录。"""
import importlib
import json
from pathlib import Path

import pytest


def api():
    """以指定能力断言建立红测，测试不触发数据库或模型。"""
    assert (Path(__file__).resolve().parents[1] / 'operations/sink.py').exists(), '缺少AG07有界接收器'
    return importlib.import_module('operations.sink')


def event():
    """生成合法固定阶段事件；只包含合成事实。"""
    return importlib.import_module('operations.events').make_event('stage', {'stage': 'tool.http'})


def test_queue_full_is_nonblocking_and_close_counts_unwritten(tmp_path):
    """尚未start不启动线程，满队列拒绝；关闭不能把丢弃声称完整落盘。"""
    sink = api().BoundedEventSink(tmp_path, capacity=2)
    assert sink.offer(event()) and sink.offer(event())
    assert sink.offer(event()) is False
    state = sink.close(0)
    assert state['dropped'] == 1 and state['unwritten'] == 2
    assert state['worker_alive'] is False
    assert sink.offer(event()) is False


def test_actual_write_and_close_release_worker(tmp_path):
    """实际写入并回读事件，关闭后线程终止且队列清空；内容不能被调用方后改。"""
    sink = api().BoundedEventSink(tmp_path)
    sink.start()
    row = event()
    assert sink.offer(row)
    row['status'] = '正文'
    state = sink.close(5)
    assert state['written'] == 1 and state['unwritten'] == 0
    assert not state['worker_alive']
    lines = [json.loads(line) for p in tmp_path.glob('*.jsonl') for line in p.read_text('utf-8').splitlines()]
    assert len(lines) == 1 and lines[0]['status'] is None
    assert json.loads((tmp_path / 'status.json').read_text('utf-8'))['written'] == 1


def test_bad_event_and_unwritable_root_do_not_escape_to_business(tmp_path):
    """根被文件占用导致真实打开失败，接收端仅计错误，关闭不遗留工作线程。"""
    blocked = tmp_path / 'blocked'; blocked.write_text('自有文件', encoding='utf-8')
    sink = api().BoundedEventSink(blocked)
    assert not sink.offer({'eventType': 'stage', 'durationMs': float('nan')})
    sink.start()
    assert sink.offer(event())
    state = sink.close(5)
    assert state['sink_error'] >= 1 and state['unwritten'] >= 1
    assert not state['worker_alive']


def test_rotation_has_hard_total_file_bound(tmp_path):
    """缩小测试文件阈值走真实轮换，最多保留current及两份旧文件，不碰其他证据。"""
    keep = tmp_path / 'business-audit.log'; keep.write_text('保留', encoding='utf-8')
    sink = api().BoundedEventSink(tmp_path, max_file_bytes=1600, max_files=3)
    for _ in range(12):
        assert sink.offer(event())
    sink.start(); state = sink.close(5)
    assert state['written'] == 12 and not state['worker_alive']
    files = list(tmp_path.glob('*.jsonl'))
    assert 1 <= len(files) <= 3
    assert all(p.stat().st_size <= 1600 for p in files)
    assert keep.read_text('utf-8') == '保留'


@pytest.mark.parametrize('limits', [{'capacity': 257}, {'max_file_bytes': 21 * 1024 * 1024},
                                   {'max_files': 6}, {'retention_days': 8}])
def test_configuration_cannot_expand_frozen_bounds(tmp_path, limits):
    """测试可以缩小边界，但生产误配置不允许突破冻结的硬上限。"""
    with pytest.raises(ValueError):
        api().BoundedEventSink(tmp_path, **limits)


def test_idle_heartbeat_expires_owned_logs_without_new_business(tmp_path):
    """没有新业务也必须处理7天保留期；确定性调用心跳，不用真实等待7天。"""
    import os
    old = tmp_path / 'events.jsonl'
    old.write_text('旧运维事件', encoding='utf-8')
    os.utime(old, (1, 1))
    audit = tmp_path / 'business-audit.log'
    audit.write_text('保留', encoding='utf-8')
    sink = api().BoundedEventSink(tmp_path)
    sink._status()
    assert not old.exists(), '空闲心跳必须删除过期自有事件'
    assert audit.read_text('utf-8') == '保留'
    assert sink.snapshot()['accepted'] == 0


def test_shutdown_status_distinguishes_consumer_stop_from_thread_liveness(tmp_path):
    """落盘收尾不能伪造线程已退，也不能永远看似消费中；同时保存精确状态。"""
    sink = api().BoundedEventSink(tmp_path)
    sink.start()
    state = sink.close(5)
    final = json.loads((tmp_path / 'status.json').read_text('utf-8'))
    assert final.get('consumer_stopped') is True
    assert state['worker_alive'] is False


def test_parent_reparse_guard_refuses_before_file_creation(tmp_path, monkeypatch):
    """模拟操作系统报告父目录为重解析点，拒绝先于创建；不需要改系统挂载或权限。"""
    parent = tmp_path / 'parent'
    original = Path.is_junction
    monkeypatch.setattr(Path, 'is_junction', lambda path: path == parent or original(path))
    sink = api().BoundedEventSink(parent / 'child')
    assert sink.offer(event())
    sink.start()
    state = sink.close(5)
    assert state['written'] == 0 and state['sink_error'] >= 1
    assert not parent.exists()
