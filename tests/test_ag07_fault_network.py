"""AG07父/子进程网络守卫：只放行登记回环服务，模型端点在DNS/连接前失败。"""
from pathlib import Path
import importlib
import pytest


def api():
    """缺实现时只形成离线红测，不发真实网络探针。"""
    assert Path('tests/ag07_operations/fault_network.py').exists(), '缺少零模型网络隔离'
    return importlib.import_module('tests.ag07_operations.fault_network')


@pytest.mark.parametrize('destination',[('example.com',443),('127.0.0.1',3306),('localhost',13371),('127.0.0.1',13326)])
def test_unregistered_destination_rejected(destination):
    """不允许借回环名称访问旧库或通过域名解析模型地址。"""
    with pytest.raises(ValueError):api().validate_destination(destination)


def test_explicit_current_and_fresh_targets_only():
    """新目标端口仅本阶段注册的三个恢复实例；不会放开整个localhost。"""
    for port in (13371,13372,13373,13374,18071,18072,18073,18074,18075):
        api().validate_destination(('127.0.0.1',port))
        api().validate_destination((b'127.0.0.1',port))


def test_installed_guard_blocks_all_socket_entrypoints_and_restores():
    """检验实际安装而非仅校验函数：禁止地址在底层发送前失败，异常退出恢复原函数。"""
    import socket
    original=socket.socket.connect,socket.socket.connect_ex,socket.getaddrinfo
    with pytest.raises(RuntimeError,match='结束测试窗口'):
        with api().local_only(),socket.socket() as sock:
            for method in (sock.connect,sock.connect_ex):
                with pytest.raises(ValueError,match='ag07_unregistered_destination'):
                    method(('127.0.0.1',3306))
            with pytest.raises(ValueError,match='ag07_unregistered_destination'):
                socket.getaddrinfo('example.com',443)
            raise RuntimeError('结束测试窗口')
    assert (socket.socket.connect,socket.socket.connect_ex,socket.getaddrinfo)==original


def test_windows_event_loop_self_pipe_precedes_business_network_guard():
    """Windows自唤醒管道先建立，业务生命周期仍拒绝未登记连接，不能为此放开随机端口。"""
    import asyncio
    import socket
    assert hasattr(api(),'guarded_runner'),'缺少Windows事件循环自唤醒前置'
    async def work():
        """真实事件循环运行一个零业务任务；只测网络拦截，不发外部请求。"""
        await asyncio.sleep(0)
        with socket.socket() as sock,pytest.raises(ValueError):sock.connect(('127.0.0.1',3306))
        return 'completed'
    with api().guarded_runner() as runner:assert runner.run(work())=='completed'
