"""AG03真实验收共享服务生命周期：仅显式请求此夹具的测试才启动独占双服务。

全会话只启动一组服务和一个证据目录，避免跨模块重复创建目录；每个测试仍独立
创建合成身份。缺配置必须失败，不能跳过或回退模型替身，最后只关闭本任务进程。
"""
import os
import pytest


@pytest.fixture(scope='session')
def production_chain():
    """读取本轮私有配置及唯一证据目录，启动生产装配；任何退出路径均回收自有进程。"""
    from tests.task_online_support import OnlineTaskEnvironment
    config=os.environ.get('AG03_TASK_ONLINE_CONFIG')
    attempt=os.environ.get('AG03_TASK_CHAIN_ATTEMPT')
    assert config,'真实组合环境不可缺失或跳过'
    assert attempt,'每轮必须指定不覆盖的证据目录'
    environment=OnlineTaskEnvironment(config,attempt)
    try:
        yield environment.start()
    finally:
        environment.close()
