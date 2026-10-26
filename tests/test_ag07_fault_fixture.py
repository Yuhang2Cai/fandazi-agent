"""AG07真实存储装配的离线守卫；错误配置或重用准备额度不能触及数据库和模型。"""
import importlib
from pathlib import Path
import pytest


def api():
    """实现缺失形成明确断言；此测试本身不启动服务。"""
    assert Path('tests/ag07_operations/fault_fixture.py').exists(),'缺少零模型真实存储装配'
    return importlib.import_module('tests.ag07_operations.fault_fixture')


def configuration():
    """全部是合成测试值，不包含实际服务凭据。"""
    return dict(AG07_FIXTURE_MODE='ag07-07-zero-model',AG07_DB_PORT='13371',
        AG07_DB_NAME='dianping_intent',DB_USERNAME='fixture',DB_PASSWORD='synthetic',
        AGENT_INTERNAL_TOKEN='x'*48,SPRING_BOOT_BASE_URL='http://127.0.0.1:18073',
        AG07_ALLOW_FIXTURE_WRITES='1')


@pytest.mark.parametrize('key,value',[('AG07_DB_PORT','13326'),('AG07_DB_NAME','other'),
    ('SPRING_BOOT_BASE_URL','http://localhost:18073'),('AG07_ALLOW_FIXTURE_WRITES','true')])
def test_bad_environment_rejected_before_connections(key,value):
    """旧数据库、名称回退和隐式开关均须在创建连接池之前拒绝。"""
    config=configuration();config[key]=value
    with pytest.raises(ValueError):api().validate_environment(config)


def test_restored_database_must_pair_with_restore_port():
    """新库不能误用源端口；合法新库/端口组合允许后续独立恢复读验。"""
    config=configuration();config.update(AG07_DB_PORT='13373',AG07_DB_NAME='ag07_restore_agent',AG07_ALLOW_FIXTURE_WRITES='0')
    assert api().validate_environment(config)['port']==13373
    config['AG07_DB_PORT']='13371'
    with pytest.raises(ValueError):api().validate_environment(config)


def test_prepare_operations_are_one_shot_and_read_only_mode_blocks_writes():
    """失败前消费准备额度，重启后的只读进程不能再次建立前置或消费恢复预算。"""
    gate=api().FixtureGate(True)
    for operation in ('claim','save','goal_state','recovery_budget'):
        gate.reserve(operation)
        with pytest.raises(ValueError):gate.reserve(operation)
    readonly=api().FixtureGate(False)
    readonly.reserve('load')
    with pytest.raises(ValueError):readonly.reserve('save')


def test_every_operation_is_bounded_even_reads():
    """读请求也有限额；未知动作不会转发给存储，不能循环核查维持进度。"""
    gate=api().FixtureGate(False)
    with pytest.raises(ValueError):gate.reserve('execute')
    for _ in range(32):gate.reserve('load')
    with pytest.raises(ValueError):gate.reserve('load')


@pytest.mark.parametrize('fault',[None,'foreign_jwt','foreign_fence','foreign_run'])
def test_storage_route_binds_nested_scope_before_read(fault):
    """实际ASGI入口必须识别冻结协议的嵌套scope，跨主体不能读库，异主结果不返回。"""
    import time
    import jwt
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from tests.test_task_lifecycle_protocol import v22_request
    raw=v22_request();calls=[];secret='x'*48
    def load(run_id):
        """只替代本测试外部数据库，记录是否越过鉴权；不冒称真实持久化通过。"""
        calls.append(run_id)
        return dict(runId=run_id,userId='other' if fault=='foreign_run' else raw['userId'],sessionId=raw['sessionId'])
    app=FastAPI();api().install_storage_route(app,SimpleNamespace(runs=SimpleNamespace(load=load)),None,secret,api().FixtureGate(False))
    if fault=='foreign_fence':raw['context']['taskAdmission']['fence']['scope']['userId']='other'
    token=jwt.encode(dict(sub='other' if fault=='foreign_jwt' else raw['userId'],exp=int(time.time())+60),secret,algorithm='HS256')
    with TestClient(app) as client:
        response=client.post('/internal/v2/agent/ag07-storage',json={'op':'load','request':raw},headers={'Authorization':'Bearer '+token})
    assert response.status_code==(200 if fault is None else 403)
    assert len(calls)==(0 if fault in ('foreign_jwt','foreign_fence') else 1)


def test_model_use_always_fails_in_zero_model_fixture():
    """零模型阶段不允许用固定回答掩盖意外分类，更不连接外部模型。"""
    with pytest.raises(AssertionError,match='ag07_zero_model_violation'):api().NoModels().decide('你好','trace')


def test_private_maintenance_changes_real_admission_and_rejects_unknown_actions():
    """受信通道只能切实际准入，不能以状态字典伪造维护；控制许可仍可用。"""
    from types import SimpleNamespace
    from service.admission import AdmissionController,AdmissionDenied
    assert hasattr(api(),'control_command'),'缺少受信私有维护通道'
    controller=AdmissionController(enabled=True)
    app=SimpleNamespace(state=SimpleNamespace(admission=controller,work_lifecycle=SimpleNamespace(stats={'active':0,'peak':0})))
    result=api().control_command(app,{'id':'a'*32,'op':'maintenance_on'})
    assert result['admission']['maintenance'] is True
    with pytest.raises(AdmissionDenied):controller.acquire('synthetic')
    lease=controller.acquire('synthetic',control=True);lease.close()
    api().control_command(app,{'id':'b'*32,'op':'maintenance_off'})
    assert controller.snapshot()['maintenance'] is False
    for command in ({'id':'../file','op':'status'},{'id':'a'*32,'op':'execute'},{'id':'a'*32,'op':'status','path':'other'}):
        with pytest.raises(ValueError):api().control_command(app,command)


def test_baseline_status_marks_missing_counters_unknown(monkeypatch):
    """AG06缺少AG07计数器时明确未覆盖，不能伪造零在途或允许旧版维护开关。"""
    from types import SimpleNamespace
    app=SimpleNamespace(state=SimpleNamespace())
    monkeypatch.setenv('AG07_RELEASE_KIND','ag06-stable')
    result=api().control_command(app,{'id':'c'*32,'op':'status'})
    assert result['work']=={'coverage':'unsupported'}
    with pytest.raises(ValueError):api().control_command(app,{'id':'c'*32,'op':'maintenance_on'})
    monkeypatch.setenv('AG07_RELEASE_KIND','candidate')
    with pytest.raises(ValueError):api().control_command(app,{'id':'c'*32,'op':'status'})


@pytest.mark.parametrize('recorded',[False,None,True])
def test_claim_requires_committed_history_before_any_store_write(recorded):
    """夹具必须在认领前核权威历史；失败只消耗请求额度，不能制造不可修复的半套准备状态。"""
    import time,jwt
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from tests.test_task_lifecycle_protocol import v22_request
    raw=v22_request();calls=[];secret='x'*48
    async def admission(request):
        """合成权威回读只验证装配守卫，不声称真实历史已持久。"""
        return {'source':{'historyRecorded':recorded}}
    def claim(request,proof):
        """记录数据库写边界是否被调用。"""
        calls.append(True);return {'disposition':'claimed'}
    app=FastAPI();api().install_storage_route(app,SimpleNamespace(claim=claim),SimpleNamespace(admission=admission),secret,api().FixtureGate(True))
    token=jwt.encode({'sub':raw['userId'],'exp':int(time.time())+60},secret,algorithm='HS256')
    with TestClient(app) as client:
        response=client.post('/internal/v2/agent/ag07-storage',json={'op':'claim','request':raw},headers={'Authorization':'Bearer '+token})
    assert response.status_code==(200 if recorded is True else 422)
    assert len(calls)==(1 if recorded is True else 0)
