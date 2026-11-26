"""AG06快照金标：复制次数、线程交接、真实MySQL版本/回滚与未知写保护，不删关键保存。"""
import asyncio
import copy
import importlib
import importlib.util
import threading
from types import SimpleNamespace

import pytest

from service import telemetry
from service.engine import RunEngine
from conversation.task_control import TaskRuntime
from conversation.tasks import TaskConflict,TaskFenced
from tests.task_test_support import task_case


def checkpoints():
    """先断言缺少所有权能力，不能将ModuleNotFoundError当指定红测。"""
    assert importlib.util.find_spec('service.checkpoints') is not None,'缺少显式独立快照所有权'
    return importlib.import_module('service.checkpoints')


def test_frozen_checkpoint_keeps_every_fact_and_inspection_cannot_mutate_it():
    """源状态及调试读副本变化均不能污染真正待存快照，四类事实和大结果引用完整保留。"""
    api=checkpoints()
    state={'slots':{'quantity':2},'knownObjects':[{'id':'same-object'}],'constraints':[{'budget':80}],
        'corrections':[{'old':1,'new':2}],'pending':['未完成写入核查'],
        'completedTasks':{'done':{'outputRef':'sha256:synthetic-large'}},'inFlightWrite':'original-key','uncertain':True}
    before=copy.deepcopy(state);owned=api.freeze_checkpoint(state)
    state['slots']['quantity']=9;state['pending'].clear()
    visible=owned.payload;visible['completedTasks'].clear()
    assert owned.payload==before,'快照被源状态或公开检查副本污染'


def test_owned_checkpoint_can_only_transfer_to_storage_once():
    """消费后不可重复复用同一可变对象，以免元数据或失败重试偷偷修改已提交版本。"""
    api=checkpoints();owned=api.freeze_checkpoint({'slots':{'quantity':2}})
    assert owned.take_for_storage()=={'slots':{'quantity':2}}
    with pytest.raises(ValueError,match='消费'):owned.take_for_storage()


def test_owned_identity_and_source_version_cannot_be_rebound():
    """冻结时的归属与CAS锚点是只读的，后续代码不能意外改成新版本而使旧状态覆盖新节点。"""
    api=checkpoints();owned=api.freeze_checkpoint({'runId':'r','userId':'u','sessionId':'s','checkpointVersion':3})
    with pytest.raises(AttributeError):owned.identity=('foreign','u','s')
    with pytest.raises(AttributeError):owned.source_checkpoint_version=4
    assert owned.identity==('r','u','s') and owned.source_checkpoint_version==3


def test_engine_uses_owned_path_and_freezes_before_thread_handoff(monkeypatch):
    """存储线程暂停时主循环修改源对象，实际保存仍为交接前数据，且不会再走公开防御复制。"""
    records=[];monkeypatch.setattr(telemetry,'recorder',telemetry.Recorder(sink=records.append))
    entered=threading.Event();release=threading.Event();saved=[]
    class Store:
        """显式拥有内部路径的存储边界，公开路径在本例必须不可达。"""
        def save(self,state):raise AssertionError('引擎没有选择已拥有快照路径')
        def save_owned(self,owned):
            """屏障精确控制交接，不依赖线程sleep猜测竞态。"""
            entered.set();assert release.wait(3);saved.append(copy.deepcopy(owned.take_for_storage()))
    async def scenario():
        engine=RunEngine(None,None,None,Store());state={'runId':'run','userId':'user','sessionId':'session','slots':{'quantity':2},'completedTasks':{'done':1}}
        pending=asyncio.create_task(engine.save(state,record_pending=False))
        try:
            assert await asyncio.to_thread(entered.wait,1),'未交接给owned存储'
            state['slots']['quantity']=9;state['completedTasks']['later']=2
            release.set();await pending
        finally:release.set();await asyncio.gather(pending,return_exceptions=True)
    asyncio.run(scenario())
    assert saved[0]['slots']['quantity']==2 and saved[0]['completedTasks']=={'done':1}
    assert sum(r['counters'].get('copies',0) for r in records)==1


def test_task_runtime_native_save_freezes_exactly_once(task_case,monkeypatch):
    """真实任务路径原来复制三次；固定为一次交接，但guard、锁和MySQL版本仍运行。"""
    c=task_case;records=[];monkeypatch.setattr(telemetry,'recorder',telemetry.Recorder(sink=records.append))
    class Authority:
        """仅固定已登记许可，下面的本地guard/保存/CAS全部使用真实MySQL。"""
        async def admission(self,request):return c['authoritative']
    async def scenario():
        runtime=TaskRuntime(c['store'],Authority(),enabled=True)
        token=runtime.current.set({'fence':c['fence'],'owner':c['owner'],'request':c['request'],'save_lock':asyncio.Lock()})
        try:await runtime.save(c['state'])
        finally:runtime.current.reset(token)
    asyncio.run(scenario())
    copies=sum(r['counters'].get('copies',0) for r in records)
    assert copies==1,f'任务保存仍有冗余复制：实际{copies}次'
    assert c['runs'].load(c['request'].run_id)['checkpointVersion']==c['state']['checkpointVersion']


def test_native_owned_save_rejects_late_version_and_preserves_successful_nodes(task_case):
    """旧版本晚到必须CAS拒绝，不能覆盖刚提交的纠正或已完成DAG节点。"""
    api=checkpoints();c=task_case
    assert hasattr(c['store'],'save_checkpoint_owned'),'任务仓储缺少有界所有权入口'
    stale=api.freeze_checkpoint(c['state'])
    latest={**copy.deepcopy(c['state']),'slots':{'quantity':2},'completedTasks':{'done':{'value':'已提交'}}}
    version=c['store'].save_checkpoint_owned(c['fence'],c['owner'],api.freeze_checkpoint(latest))
    with pytest.raises(TaskConflict,match='检查点版本'):c['store'].save_checkpoint_owned(c['fence'],c['owner'],stale)
    result=c['runs'].load(c['request'].run_id)
    assert result['checkpointVersion']==version and result['completedTasks']==latest['completedTasks'] and result['slots']=={'quantity':2}


def test_control_between_freeze_and_thread_commit_rejects_old_owned_snapshot(task_case):
    """线程已捕获快照但尚未入事务时暂停，恢复原检查点必须保留，旧快照不能晚写。"""
    from concurrent.futures import ThreadPoolExecutor
    api=checkpoints();c=task_case;owned=api.freeze_checkpoint(c['state']);entered=threading.Event();release=threading.Event()
    assert hasattr(c['store'],'save_checkpoint_owned'),'owned路径仍必须接受真实围栏'
    def delayed_save():
        """线程屏障发生在真实MySQL事务前，控制可先提交新代次。"""
        entered.set();assert release.wait(3)
        return c['store'].save_checkpoint_owned(c['fence'],c['owner'],owned)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(delayed_save)
        try:
            assert entered.wait(1);ack=c['store'].apply_once(c['command']);assert ack['status']=='checkpoint_saved'
            after=c['runs'].load(c['request'].run_id);release.set()
            with pytest.raises(TaskFenced):future.result(timeout=3)
            assert c['runs'].load(c['request'].run_id)==after
        finally:release.set()


def test_owned_save_failure_rolls_back_snapshot_and_task_version(task_case,monkeypatch):
    """真实JSON已写事务后故障，私有状态和版本均回滚，不留下半状态或丢未知写。"""
    api=checkpoints();c=task_case;before=c['runs'].load(c['request'].run_id)
    assert hasattr(c['runs'],'save_owned'),'基础仓储缺少owned路径'
    original=c['runs'].save_owned
    def fail_after_write(owned,*,connection=None):
        """在真实SQL执行后、外层事务提交前抛错，用读回检查回滚而非只检查异常。"""
        original(owned,connection=connection);raise RuntimeError('合成提交前故障')
    monkeypatch.setattr(c['runs'],'save_owned',fail_after_write)
    changed={**c['state'],'inFlightWrite':'original-write','uncertain':True}
    with pytest.raises(RuntimeError,match='合成提交前'):c['store'].save_checkpoint_owned(c['fence'],c['owner'],api.freeze_checkpoint(changed))
    assert c['runs'].load(c['request'].run_id)==before
    monkeypatch.setattr(c['runs'],'save_owned',original)
    version=c['store'].save_checkpoint_owned(c['fence'],c['owner'],api.freeze_checkpoint(changed))
    assert version==before['checkpointVersion']+1
    result=c['runs'].load(c['request'].run_id);assert result['inFlightWrite']=='original-write' and result['uncertain'] is True


def test_restart_reads_all_facts_large_reference_and_unknown_write(task_case):
    """重新装配真实仓储后完整回读四类事实、大结果引用和原写键，不依赖进程对象。"""
    from service.state import MySqlRunStore
    api=checkpoints();c=task_case
    state={**copy.deepcopy(c['state']),'knownObjects':[{'id':'object'}],'constraints':[{'budget':80}],
        'corrections':[{'old':1,'new':2}],'pending':['待核查'],
        'largeResultRef':{'sha256':'a'*64,'objectKey':'synthetic-blob'},'inFlightWrite':'original','uncertain':True}
    assert hasattr(c['store'],'save_checkpoint_owned'),'缺少owned检查点入口'
    c['store'].save_checkpoint_owned(c['fence'],c['owner'],api.freeze_checkpoint(state))
    rebuilt=MySqlRunStore(c['store'].engine);result=rebuilt.load(c['request'].run_id)
    for key in ['knownObjects','constraints','corrections','pending','largeResultRef','inFlightWrite','uncertain','completedTasks']:
        assert result[key]==state[key],key+'在重启后丢失或被改写'
