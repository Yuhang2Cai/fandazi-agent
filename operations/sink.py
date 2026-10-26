"""有界本地事件接收器：业务线程只校验并非阻塞入队，文件IO仅由自有worker承担。

每个实例使用独立目录；只轮换events系列文件，不删除业务审计。关闭有上限，
未落盘和仍在执行的worker明确报告，禁止把队列丢弃或线程超时冒称全部完成。
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from queue import Queue, Empty, Full
import sys
import threading
import time
import uuid

from operations.events import make_event


def configured_runtime() -> dict | None:
    """读取固定仓库配置及受信部署环境；仅构造应用资源，仍须lifespan显式start。

    默认关闭不建目录。每个进程/应用分配独立随机instance目录；配置非法在启动前
    明确失败，不能带病开启观测后再隐瞒其不可用。此函数不读取密钥或用户数据。
    """
    import yaml
    path = Path(__file__).resolve().parents[1] / 'config/operations.yaml'
    config = yaml.safe_load(path.read_text('utf-8'))
    enabled = os.getenv('AG07_OPERATIONS_ENABLED', str(config['enabled'])).lower()
    if enabled not in {'true', 'false'}:
        raise ValueError('invalid_operations_switch')
    if enabled == 'false':
        return None
    root = Path(os.getenv('AG07_OPERATIONS_ROOT', ''))
    if not root.is_absolute() or root.is_symlink():
        raise ValueError('private_operations_root_required')
    if config['max_record_bytes'] != 8192 or config['close_timeout_seconds'] != 5:
        raise ValueError('changed_operations_hard_limit')
    instance = uuid.uuid4().hex
    fields = {'service': 'agent', 'instanceId': instance,
              'releaseId': os.getenv('AGENT_BUILD_VERSION', 'unknown')}
    # 部署版本只允许固定源码身份，未声明合法版本时启动明确报错，不能记录任意标签。
    make_event('heartbeat', fields)
    sink = BoundedEventSink(root / instance, capacity=config['queue_capacity'],
                            max_file_bytes=config['max_file_bytes'], max_files=config['max_files'],
                            retention_days=config['retention_days'])
    return {'sink': sink, 'fields': fields}


class BoundedEventSink:
    """只持有安全事件字节的接收器；构造不创建线程，应用生命周期显式start/close。"""

    def __init__(self, root, *, capacity=256, max_file_bytes=20 * 1024 * 1024,
                 max_files=5, retention_days=7):
        """指定专属绝对目录及可收紧的限制；超出冻结硬边界抛ValueError。"""
        values = ((capacity, 256), (max_file_bytes, 20 * 1024 * 1024), (max_files, 5), (retention_days, 7))
        if any(type(value) is not int or not 1 <= value <= limit for value, limit in values):
            raise ValueError('invalid_sink_limits')
        self.root = Path(root)
        if not self.root.is_absolute():
            raise ValueError('sink_root_must_be_absolute')
        self.capacity, self.max_file_bytes = capacity, max_file_bytes
        self.max_files, self.retention_days = max_files, retention_days
        self._queue = Queue(capacity)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._closed = False
        self._accepted = self._written = self._dropped = self._errors = 0
        self._last_flush = None

    def offer(self, event: dict) -> bool:
        """重新白名单构造并复制事件；满队列、非法值或已关闭返回False，不做文件IO。"""
        try:
            if not isinstance(event, dict):
                raise ValueError('invalid_event')
            clean = make_event(event.get('eventType'), event)
            data = (json.dumps(clean, ensure_ascii=True, allow_nan=False, separators=(',', ':')) + '\n').encode('utf-8')
            if len(data) > min(8192, self.max_file_bytes):
                raise ValueError('event_too_large')
        except Exception:
            with self._lock:
                self._dropped += 1
            return False
        # 锁内仅操作计数和内存队列；不等待磁盘、worker或可用队列空间。
        with self._lock:
            if self._closed:
                self._dropped += 1
                return False
            try:
                self._queue.put_nowait(data)
            except Full:
                self._dropped += 1
                return False
            self._accepted += 1
            return True

    def start(self) -> None:
        """只启动本对象的单个守护worker；重复start不重复消费，关闭后不重启。"""
        with self._lock:
            if self._closed:
                raise ValueError('sink_closed')
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name='ag07-event-sink', daemon=True)
            self._thread.start()

    def snapshot(self) -> dict:
        """返回内存计数；unwritten包含排队/正在写/写失败，不隐瞒失去的已接收事件。"""
        with self._lock:
            return {'accepted': self._accepted, 'written': self._written, 'dropped': self._dropped,
                    'sink_error': self._errors, 'queued': self._queue.qsize(),
                    'unwritten': self._accepted - self._written, 'last_flush': self._last_flush,
                    'closed': self._closed, 'worker_alive': bool(self._thread and self._thread.is_alive())}

    def close(self, timeout_seconds: float = 5) -> dict:
        """禁止新入队并最多等待5秒；超时不强杀线程，实际占用与未写数量原样返回。"""
        if type(timeout_seconds) not in (float, int) or not 0 <= timeout_seconds <= 5:
            raise ValueError('invalid_close_timeout')
        with self._lock:
            self._closed = True
            self._stop.set()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout_seconds)
        return self.snapshot()

    def _prepare(self):
        """拒绝符号链接目录；本函数只在worker执行，创建失败不阻塞调用线程。"""
        # 只查末级会漏掉父目录junction；整个路径均须属于声明的私有目录链。
        for path in (self.root, *self.root.parents):
            self._reject_link(path)
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _reject_link(path):
        """同时拒绝符号链接和Windows目录重解析点，不沿重定向路径轮换日志。"""
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise OSError('sink_path_link')

    def _path(self, index):
        """固定文件名不接受用户路径，删除/替换范围仅限本实例目录内轮换文件。"""
        return self.root / ('events.jsonl' if index == 0 else f'events.{index}.jsonl')

    def _expire(self):
        """新写与空闲心跳均检查保留期，防止没有新请求时过期日志永久留存。"""
        self._prepare()
        cutoff = time.time() - self.retention_days * 86400
        # 最长保留期同样覆盖当前旧文件；不扫描或删除任何其他命名的日志。
        for index in range(self.max_files):
            path = self._path(index)
            self._reject_link(path)
            if path.exists() and path.stat().st_mtime < cutoff:
                path.unlink()

    def _write(self, data):
        """真实追加一行并关闭句柄；轮换先删最旧，容量包含当前文件而非额外保留一份。"""
        self._expire()
        current = self._path(0)
        if current.exists() and current.stat().st_size + len(data) > self.max_file_bytes:
            oldest = self._path(self.max_files - 1)
            if oldest.exists():
                oldest.unlink()
            for index in range(self.max_files - 2, -1, -1):
                source = self._path(index)
                if source.exists():
                    source.replace(self._path(index + 1))
        with current.open('ab') as handle:
            handle.write(data)
        with self._lock:
            self._written += 1
            self._last_flush = datetime.now(timezone.utc).isoformat()

    def _status(self, finalizing=False):
        """原子保存小状态；只输出固定计数，异常正文不进入stderr或文件。"""
        try:
            self._expire()
            temp, dest = self.root / 'status.tmp', self.root / 'status.json'
            self._reject_link(temp)
            self._reject_link(dest)
            state = self.snapshot()
            state['heartbeat'] = datetime.now(timezone.utc).isoformat()
            # 当前线程尚在写收尾文件，不能伪造worker_alive=false；单列消费已结束。
            state['consumer_stopped'] = finalizing
            temp.write_text(json.dumps(state, allow_nan=False), encoding='utf-8')
            temp.replace(dest)
        except Exception:
            with self._lock:
                self._errors += 1
            print('AG07_MONITOR_UNAVAILABLE', file=sys.stderr)

    def _run(self):
        """按接收顺序消费，错误计数并继续关闭收束；不重试业务或调用任何网络。"""
        last_status = 0.0
        try:
            while not self._stop.is_set() or not self._queue.empty():
                try:
                    data = self._queue.get(timeout=0.1)
                except Empty:
                    data = None
                if data is not None:
                    try:
                        self._write(data)
                    except Exception:
                        with self._lock:
                            self._errors += 1
                    finally:
                        self._queue.task_done()
                if time.monotonic() - last_status >= 10:
                    self._status()
                    last_status = time.monotonic()
        finally:
            self._status(finalizing=True)
