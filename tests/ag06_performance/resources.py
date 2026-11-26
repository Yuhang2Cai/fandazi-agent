"""AG06资源仪器：沿原250ms/RSS口径，修复进程CPU相邻区间采样。

仅观察本轮拥有的服务树，不发业务请求。复用AG05的采样线程与停止协议，
按PID和创建时间保存Process计数器，避免每轮首次读数恒0及PID复用污染。
"""
import time
import psutil
from tests.ag05_evaluation.performance import _ResourceMonitor


class ResourceMonitor(_ResourceMonitor):
    """保存本轮进程CPU计数器；首个区间仅建立基线，随后报告实际CPU使用率。"""

    def __init__(self,environment):
        """绑定既有owned进程环境；缓存仅在本仪器生命周期内存在，不跨格复用。"""
        super().__init__(environment)
        self._cpu_processes={}

    def _snapshot(self):
        """返回同一时刻RSS/CPU及主机资源；进程退出时清掉计数器，异常不伪造正CPU。"""
        rss=0;cpu=0.0;current={};primed=True
        for owned in self.environment.processes:
            process=owned.process
            if process is None or process.poll() is not None:continue
            try:
                parent=psutil.Process(process.pid);values=[parent,*parent.children(recursive=True)]
            except (psutil.Error,OSError):continue
            for discovered in values:
                try:
                    # 创建时间区分同PID的新进程；不能把上一进程的CPU基线借给后继进程。
                    key=(discovered.pid,discovered.create_time())
                    if key in current:continue
                    value=self._cpu_processes.get(key)
                    if value is None:value=discovered;primed=False
                    current[key]=value
                    rss+=int(value.memory_info().rss)
                    cpu+=float(value.cpu_percent(interval=None))
                except (psutil.Error,OSError):continue
        # 已退出的进程对象不积累；只有当前仍属于本轮服务树的身份参与下一次增量。
        self._cpu_processes=current;memory=psutil.virtual_memory()
        return {'timestamp':time.time(),'total_bytes':int(memory.total),'available_bytes':int(memory.available),
            'system_cpu_percent':float(psutil.cpu_percent(interval=None)),
            'process_rss_bytes':rss,'process_cpu_percent':cpu,'process_cpu_primed':bool(current) and primed}
