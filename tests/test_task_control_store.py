"""TL-05控制入口行为测试：真实内部JWT与精确命令；缺路由必须按业务状态断言失败。"""
import time
import jwt
from fastapi.testclient import TestClient
from service.app import create_app
from tests.task_test_support import task_case
from conversation.tasks import TaskConflict,TaskFenced
import copy
import pytest

# 合成鉴权材料只用于隔离测试，不读取本机真实凭证。
KEY='synthetic-ag03-agent-control-secret-32-characters'


def command(scope=None,**changes):
    """人工固定Spring已预备的下一代次，不能由被测模块推导预期版本。"""
    value=dict(schemaVersion='2.2',commandId='synthetic-control',scope=scope or dict(userId='910001',sessionId='synthetic-session',conversationEpoch='synthetic-epoch'),
        action='pause',decision='apply',focusVersion=2,targets=[dict(conversationTaskId='synthetic-task',runId=None,expectedTaskVersion=2,expectedGeneration=2,checkpointRef=None)],
        sourceMessageId='synthetic-control-source')
    return {**value,**changes}


def headers(user='910001'):
    """短期JWT绑定人工账号；无内部密钥或账号不符的请求须在存储之前拒绝。"""
    return {'Authorization':'Bearer '+jwt.encode(dict(sub=user,exp=int(time.time())+60),KEY,algorithm='HS256')}


def test_control_endpoint_must_persist_and_read_safe_ack():
    """S11/S23：无在途run的新task控制可安全落收件箱，同命令GET回读，不能返回404或内存成功。"""
    from types import SimpleNamespace
    # 后续实际MySQL测试将注入生产控制仓储；本例只冻结缺入口的指定HTTP断言。
    engine=SimpleNamespace(task_controls=None)
    with TestClient(create_app(engine=engine,internal_secret=KEY)) as client:
        response=client.post('/internal/v2/agent/task-controls',json=command(),headers=headers())
        assert response.status_code!=404,'控制命令必须进入持久收件箱而非缺失路由'
        # 未装配真实仓储应明确503，绝不能借进程内字典伪造checkpoint_saved。
        assert response.status_code==503


def test_control_persists_checkpoint_and_same_command_returns_original_ack(task_case):
    """S02/S11：暂停原run/slots/已完成节点不变，同命令只追加一次公开pending。"""
    c=task_case;ack=c['store'].apply_once(c['command']);assert ack['status']=='checkpoint_saved'
    after=c['runs'].load(c['request'].run_id);assert after['phase']=='reason' and after['slots']==c['state']['slots']
    assert after['completedTasks']==c['state']['completedTasks'];version=c['ledger'].load_snapshot(c['scope']).version
    assert c['store'].apply_once(c['command'])==ack and c['ledger'].load_snapshot(c['scope']).version==version
    assert c['store'].lookup(c['scope'],c['command']['commandId'])==ack
    changed={**c['command'],'action':'cancel'}
    with pytest.raises(TaskConflict):c['store'].apply_once(changed)


def test_control_rollback_keeps_checkpoint_ack_and_pending_atomic(task_case,monkeypatch):
    """公开pending失败时私有检查点/代次和收件回执整体回滚，不产生半份暂停成功。"""
    c=task_case;before=c['runs'].load(c['request'].run_id);snapshot=c['ledger'].load_snapshot(c['scope'])
    def fail(*args,**kwargs):raise RuntimeError('合成公开事件写入故障')
    monkeypatch.setattr(c['ledger'],'append_events',fail)
    with pytest.raises(RuntimeError,match='合成公开事件'):c['store'].apply_once(c['command'])
    assert c['runs'].load(c['request'].run_id)==before and c['ledger'].load_snapshot(c['scope'])==snapshot
    assert c['store'].lookup(c['scope'],c['command']['commandId']) is None
    c['store'].guard(c['fence'],c['owner'])


def test_uncertain_write_cannot_ack_safe_cancel_or_abort(task_case):
    """S12/S13/S23：发出写结果不明时，取消/退出都保留原执行键，不把超时当未执行。"""
    c=task_case;state={**c['state'],'inFlightWrite':'original-write-key','uncertain':True};c['store'].save_checkpoint(c['fence'],c['owner'],state)
    raw={**c['command'],'action':'cancel'};ack=c['store'].apply_once(raw)
    assert ack['status']=='uncertain' and ack['writeOutcome']=='uncertain'
    aborted=c['store'].apply_once({**raw,'decision':'abort'});assert aborted['status']=='uncertain'
    assert c['runs'].load(c['request'].run_id)['inFlightWrite']=='original-write-key'
    with pytest.raises(TaskFenced):c['store'].guard(c['fence'],c['owner'])


def test_abort_tombstone_cannot_be_reversed_by_late_apply(task_case):
    """退出后迟到原apply只能回原aborted，不再推进版本/公开事件。"""
    c=task_case;first=c['store'].apply_once(c['command']);assert first['status']=='checkpoint_saved'
    aborted=c['store'].apply_once({**c['command'],'decision':'abort'});assert aborted['status']=='aborted'
    before=c['runs'].load(c['request'].run_id);version=c['ledger'].load_snapshot(c['scope']).version
    assert c['store'].apply_once(c['command'])==aborted and c['runs'].load(c['request'].run_id)==before
    assert c['ledger'].load_snapshot(c['scope']).version==version


def test_missing_checkpoint_returns_uncertain_not_safe_stop(task_case):
    """不存在的非空run引用不能凭空补安全检查点，保留checkpoint_missing等待核查。"""
    c=task_case;raw=copy.deepcopy(c['command']);raw['targets'][0].update(runId='missing-run',checkpointRef='missing-run')
    ack=c['store'].apply_once(raw);assert ack['status']=='uncertain' and ack['reasonCode']=='checkpoint_missing'


def test_http_persistent_ack_roundtrip_and_scope_isolation(task_case):
    """真实MySQL仓储通过真实ASGI鉴权路由收件和GET回读；不跨会话返回ACK。"""
    from types import SimpleNamespace
    c=task_case
    with TestClient(create_app(engine=SimpleNamespace(task_controls=c['store']),internal_secret=KEY)) as client:
        response=client.post('/internal/v2/agent/task-controls',json=c['command'],headers=headers());assert response.status_code==200
        path='/internal/v2/agent/task-controls/'+c['command']['commandId'];params=dict(sessionId=c['scope'].session_id,conversationEpoch=c['scope'].epoch)
        assert client.get(path,params=params,headers=headers()).json()==response.json()
        assert client.get(path,params={**params,'conversationEpoch':'other'},headers=headers()).status_code==404
        assert client.post('/internal/v2/agent/task-controls',json=c['command'],headers=headers('other')).status_code==403


def test_new_resume_command_after_safe_pause_keeps_original_checkpoint(task_case):
    """S02/S04：暂停提交后没有业务输入也能接收下一次恢复控制，不把旧安全墓碑当永久占用。"""
    c=task_case;assert c['store'].apply_once(c['command'])['status']=='checkpoint_saved'
    resume=copy.deepcopy(c['command']);resume.update(commandId='resume-'+c['command']['commandId'],action='resume',focusVersion=2)
    resume['targets'][0].update(expectedTaskVersion=4,expectedGeneration=3)
    try:ack=c['store'].apply_once(resume)
    except TaskConflict:pytest.fail('安全暂停后必须允许新的可信恢复命令')
    assert ack['status']=='checkpoint_saved' and c['runs'].load(c['request'].run_id)['phase']=='reason'


def test_awaiting_followup_control_does_not_mutate_terminal_run_or_revive_pending(task_case):
    """S21：Spring已关闭run的推荐任务仍可暂停/恢复，控制只改task，不改终态检查点或复活pending。"""
    c=task_case;state={**c['state'],'status':'succeeded'};c['store'].save_checkpoint(c['fence'],c['owner'],state)
    raw=copy.deepcopy(c['command']);raw['targets'][0]['runId']=None
    before=c['runs'].load(c['request'].run_id);version=c['ledger'].load_snapshot(c['scope']).version
    assert c['store'].apply_once(raw)['status']=='checkpoint_saved'
    assert c['runs'].load(c['request'].run_id)==before,'控制不能改写终态run检查点'
    assert c['ledger'].load_snapshot(c['scope']).version==version,'终态pending不能重新打开'
