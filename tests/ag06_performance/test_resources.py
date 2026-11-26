"""资源仪器的真实CPU反例；合成忙进程不发模型、网络或业务请求。"""
from types import SimpleNamespace
import importlib.util
import subprocess
import sys
import time


def test_busy_owned_process_has_positive_cpu_after_initial_baseline():
    """继承的每轮新Process会全报0；必须在同一进程相邻区间读到真实CPU增量。"""
    if importlib.util.find_spec('tests.ag06_performance.resources') is None:
        from tests.ag05_evaluation.performance import _ResourceMonitor as Monitor
    else:
        from tests.ag06_performance.resources import ResourceMonitor as Monitor
    command=[sys.executable,'-c','import time\n# 单独合成CPU负载，不访问业务或外部服务。\nend=time.monotonic()+3\nwhile time.monotonic()<end: sum(range(5000))']
    child=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    monitor=Monitor(SimpleNamespace(processes=[SimpleNamespace(process=child)]))
    try:
        monitor.start();time.sleep(1.25);rows=monitor.stop()
        assert len(rows)>=3
        assert max(row['process_cpu_percent'] for row in rows)>0,'真实忙进程被恒报0，CPU仪器无效'
        assert all(row['process_cpu_percent']>=0 and row['process_rss_bytes']>0 for row in rows)
    finally:
        # 只回收本测试刚创建的合成子进程，不触碰真实业务服务或其他任务。
        if child.poll() is None:child.terminate()
        child.wait(timeout=5)
