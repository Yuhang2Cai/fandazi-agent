"""应用级接收器资源回收验证；注入无业务引擎，不建立数据库或模型连接。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def test_app_lifespan_owns_sink_even_when_business_close_fails(tmp_path, monkeypatch):
    """关闭业务资源报错仍需回收日志线程，并保持原关闭异常；不吞异常假装健康。"""
    from service.app import create_app
    from operations import sink
    assert hasattr(sink, 'configured_runtime'), '缺少受信配置与应用生命周期接线'
    monkeypatch.setenv('AG07_OPERATIONS_ENABLED', 'true')
    monkeypatch.setenv('AG07_OPERATIONS_ROOT', str(tmp_path))
    class Owner:
        """只模拟本应用的关闭错误，不改变系统资源。"""
        async def aclose(self):
            """真实调用关闭接口并抛固定错误供身份核对。"""
            raise RuntimeError('自有资源关闭失败')
    class Engine:
        """无模型无数据库的注入引擎，关闭行为由Owner明确提供。"""
        resources = Owner()
    app = create_app(engine=Engine(), internal_secret='s' * 40)
    with pytest.raises(RuntimeError, match='自有资源关闭失败'):
        with TestClient(app):
            runtime = app.state.operations_runtime
            assert runtime['sink'].snapshot()['worker_alive']
    assert runtime['sink'].snapshot()['closed']
    assert not runtime['sink'].snapshot()['worker_alive']


def test_disabled_configuration_does_not_create_directory(tmp_path, monkeypatch):
    """默认关闭与测试关闭都不创建目录或线程，不能在导入时隐式启动。"""
    from operations import sink
    assert hasattr(sink, 'configured_runtime'), '缺少受信配置与应用生命周期接线'
    monkeypatch.setenv('AG07_OPERATIONS_ENABLED', 'false')
    target = tmp_path / 'never-created'
    monkeypatch.setenv('AG07_OPERATIONS_ROOT', str(target))
    assert sink.configured_runtime() is None
    assert not target.exists()
