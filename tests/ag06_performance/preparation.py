"""AG06前置事务适配：只隔离合成前置的建会话，真实测量入口保持并发。

固定合成前置在MySQL默认隔离下可能对不存在的session_id间隙加锁，多个建会话
事务相互等待。锁只覆盖真实前置HTTP返回前的区间，不改变产品锁、事务或自动重试。
"""
from threading import Lock
from tests.task_online_support import OnlineTaskEnvironment


class PreparationEnvironment(OnlineTaskEnvironment):
    """每个本轮服务拥有一个前置锁；不能通过此适配器宣称产品并发创建已经修复。"""

    def __init__(self,config_path,attempt):
        """沿原配置创建真实服务环境，额外锁只属于当前cell，不跨版本共享。"""
        super().__init__(config_path,attempt)
        self._fixture_seed_lock=Lock()

    def bridge(self,op,**values):
        """原样发送一次真实请求；两种创建scope的前置排队，其他桥及产品请求不取锁。"""
        if op in {'seed','goalSeed'}:
            # 前置在各自工位内完成后立即进入原计时；不批量提前生成、不重试失败事务。
            with self._fixture_seed_lock:return super().bridge(op,**values)
        return super().bridge(op,**values)
