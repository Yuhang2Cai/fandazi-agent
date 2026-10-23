"""前置隔离门禁：只串行合成建会话，测量请求与其他真实接口不得跟着全局串行。"""
import importlib
import importlib.util
import pytest
from concurrent.futures import ThreadPoolExecutor
from threading import Event,Lock
from tests.task_online_support import OnlineTaskEnvironment


@pytest.mark.parametrize('seed_op',['seed','goalSeed'])
def test_seed_transaction_is_serial_but_other_requests_remain_unblocked(monkeypatch,seed_op):
    """用可控事件证明第二个seed确实等锁，同时普通桥请求可在seed持锁时完成。"""
    assert importlib.util.find_spec('tests.ag06_performance.preparation') is not None,'缺少AG06前置事务隔离适配器'
    api=importlib.import_module('tests.ag06_performance.preparation');entered=Event();release=Event();attempted=Event();seen=[]
    class ObservedLock:
        """记录第二次确实尝试取锁；不依靠sleep猜测线程是否进入临界段。"""
        def __init__(self):self.lock=Lock();self.guard=Lock();self.count=0
        def __enter__(self):
            with self.guard:
                self.count+=1
                if self.count==2:attempted.set()
            self.lock.acquire();return self
        def __exit__(self,*args):self.lock.release()
    def forward(self,op,**values):
        """只观察适配器转发边界；这份替身不能产生任何真实业务或性能通过结果。"""
        seen.append((op,values))
        if op==seed_op and values['number']==1:entered.set();assert release.wait(3)
        return values
    monkeypatch.setattr(OnlineTaskEnvironment,'bridge',forward)
    environment=object.__new__(api.PreparationEnvironment);environment._fixture_seed_lock=ObservedLock()
    with ThreadPoolExecutor(max_workers=3) as pool:
        first=pool.submit(environment.bridge,seed_op,number=1);assert entered.wait(2)
        second=pool.submit(environment.bridge,seed_op,number=2);assert attempted.wait(2)
        try:
            assert seen==[(seed_op,{'number':1})]
            assert pool.submit(environment.bridge,'database',number=3).result(timeout=1)=={'number':3}
        finally:release.set()
        assert first.result(timeout=2)=={'number':1} and second.result(timeout=2)=={'number':2}
    assert seen==[(seed_op,{'number':1}),('database',{'number':3}),(seed_op,{'number':2})]
