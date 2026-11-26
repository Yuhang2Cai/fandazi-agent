"""有界双服务驱动自身守卫：只验证预算与拒绝，不运行服务或模型。"""
import pytest
from tests.ag07_operations.admission_journey import AdmissionJourney, destination


def test_fixed_budget_and_failed_round_cannot_retry():
    """八动作一次消费；未知错误关闭整轮，不允许补发同动作。"""
    gate = AdmissionJourney()
    for action in gate.sequence:
        with gate.sending(action):
            assert gate.snapshot()['active'] == 1
    assert gate.snapshot()['sent'] == 8
    with pytest.raises(ValueError):
        with gate.sending('held'):
            pass
    broken = AdmissionJourney()
    with pytest.raises(RuntimeError):
        with broken.sending('held'):
            raise RuntimeError('synthetic')
    with pytest.raises(ValueError):
        with broken.sending('busy'):
            pass
    assert broken.snapshot()['active'] == 0


def test_three_inflight_and_private_destination_only():
    """首请求挂起期间最多另外两个HTTP；第三额外请求和外部地址均不得发送。"""
    gate = AdmissionJourney()
    with gate.sending('held'), gate.sending('busy'), gate.sending('receipt'):
        with pytest.raises(ValueError):
            with gate.sending('foreign'):
                pass
    assert gate.snapshot()['peak'] == 3 and gate.snapshot()['sent'] == 3
    for address in [('localhost', 13371), ('127.0.0.1', 3306), ('example.com', 443), ('::1', 18074)]:
        with pytest.raises(ValueError):
            destination(address)
    for port in (13371,13372,18073,18074):
        destination(('127.0.0.1', port))


def test_live_composition_only_two_exact_greetings(monkeypatch):
    """离线检查真实协调器与屏障的接线；替换数据库装配，不把此结果当MySQL证据。"""
    import asyncio
    from tests.ag07_operations import admission_app
    from service.task_inputs import TaskInputRequest
    rows={}
    class Store:
        """仅供驱动离线自测的回执仓，正式入口必须由TaskStore创建MySQL表。"""
        def input_decision(self,scope,request,fingerprint):
            return rows.get(request)
        def save_input_decision(self,scope,request,fingerprint,result):
            rows[request]=result;return result
    monkeypatch.setenv('AG07_ADMISSION_ENABLED','true')
    monkeypatch.setattr(admission_app,'MySqlRunStore',lambda db:None)
    monkeypatch.setattr(admission_app,'ConversationStore',lambda db:None)
    monkeypatch.setattr(admission_app,'TaskStore',lambda runs,ledger:Store())
    app=admission_app.create_admission_app('x'*40,None)
    async def scenario():
        """屏障释放后只允许两次问候；非法第三次不会保存回执。"""
        app.state.journey['released'].set()
        coordinator=app.state.engine.task_inputs
        for index in range(2):
            raw=dict(schemaVersion='2.2',scope=dict(userId='u',sessionId='s',conversationEpoch='e'),
                requestId=str(index),query='你好',directory=dict(schemaVersion='2.2',focusVersion=0,throughTaskEventId=0,currentTask=None,pausedTasks=[]))
            value=await coordinator.interpret(TaskInputRequest.model_validate(raw))
            assert value['action']=='no_task' and value['intent']=='greeting'
        with pytest.raises(AssertionError,match='input_budget_exceeded'):
            await coordinator.interpret(TaskInputRequest.model_validate(raw))
    asyncio.run(scenario())
    assert len(rows)==2 and app.state.journey['classified']==2


def test_run_counts_follow_task_owner_without_cross_account_rows():
    """仅验证回读SQL的真实外键归属形状；SQLite不替代正式MySQL事务验收。"""
    import sqlite3
    from tests.ag07_operations.admission_journey import owner_count_sql
    with sqlite3.connect(':memory:') as connection:
        connection.executescript("""
            CREATE TABLE agent_conversation_tasks(conversation_task_id TEXT,user_id INTEGER);
            CREATE TABLE agent_task_runs(run_id TEXT,conversation_task_id TEXT);
            INSERT INTO agent_conversation_tasks VALUES ('mine',1),('foreign',2);
            INSERT INTO agent_task_runs VALUES ('r1','mine'),('r2','foreign'),('r3','foreign');
        """)
        sql=owner_count_sql('agent_task_runs').replace('%s','?')
        assert connection.execute(sql,(1,)).fetchone()[0]==1
        assert connection.execute(sql,(3,)).fetchone()[0]==0
    with pytest.raises(ValueError):
        owner_count_sql('arbitrary_table')
