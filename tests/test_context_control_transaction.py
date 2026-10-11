"""CC-10取消事务回归：真实MySQL同时提交原文、闭合事实和私有检查点，不牺牲持久性换性能。"""
import asyncio
from sqlalchemy import event as hooks,select
from service.state import MySqlRunStore
from service.models import RunRequest
from conversation.models import ConversationEvent
from tests.test_conversation_store import repository
from tests.test_context_execution import engine_case
from tests.test_context_interpretation import output


def test_append_position_reads_only_version_and_source_sequence(repository):
    """追加只需CAS版本和本来源下个序号，不读取或反序列化完整历史；版本冲突仍由追加事务处理。"""
    engine,scope,ledger,*_=cancel_case(repository)
    assert hasattr(ledger,'load_append_position'),'缺少轻量追加位置读取接口'
    statements=[]
    def observed(connection,cursor,statement,parameters,context,executemany):
        """只计SQL结构，不记录可能含用户原文的参数。"""
        statements.append(statement.lower())
    hooks.listen(ledger.engine,'before_cursor_execute',observed)
    try:
        assert ledger.load_append_position(scope,'source-2')==(1,1)
    finally:hooks.remove(ledger.engine,'before_cursor_execute',observed)
    assert len(statements)==1 and 'conversation_snapshots' not in statements[0]


def cancel_case(repository):
    """构造只有真实持久等待点的合成任务，没有报价、确认授权或任何业务写入。"""
    case=engine_case(repository,'group_buy_order',output('purchase'));engine,scope,ledger,*_=case
    engine.store=MySqlRunStore(ledger.engine)
    run_id='control-'+scope.session_id
    engine.store.save(dict(runId=run_id,userId=scope.user_id,sessionId=scope.session_id,intentSchemaVersion='2.0',contextProtocolVersion='2.1',
        intent='group_buy_order',phase='dealId',slots={'operation':'purchase'},status='waiting_input'))
    ledger.append_events(scope,(
        ConversationEvent(source_id='source-1',turn_seq=1,event_seq=0,run_id=run_id,trace_id='old',kind='user',body={'text':'购买套餐'}),
        ConversationEvent(source_id='source-1',turn_seq=1,event_seq=1,run_id=run_id,trace_id='old',kind='turn_closed',body={'status':'waiting_input'})),0)
    return case


def test_append_position_is_read_only_and_counts_the_exact_source(repository):
    """未知范围不建表行；旧来源取其实际末序号，其他来源/epoch不能影响它。"""
    _,scope,ledger,*_=cancel_case(repository)
    assert ledger.load_append_position(scope,'source-1')==(1,2)
    other=scope.model_copy(update={'epoch':'unused-epoch'})
    assert ledger.load_append_position(other,'source-1')==(0,1)
    with ledger.engine.connect() as connection:
        assert connection.execute(select(ledger.scopes.c.version).where(ledger.scopes.c.scope_key==other.key)).first() is None
    # 读取后其他写者推进版本，旧位置仍须被原追加CAS拒绝；不能按新读取接口跳过并发检查。
    version,seq=ledger.load_append_position(scope,'source-2')
    first=ConversationEvent(source_id='racer',turn_seq=2,event_seq=0,run_id='race',trace_id='race',kind='user',body={'text':'合成竞争输入'})
    assert ledger.append_events(scope,(first,),version).status=='accepted'
    stale=first.model_copy(update={'source_id':'source-2','event_seq':seq})
    assert ledger.append_events(scope,(stale,),version).reason=='stale_version'


def cancel(case):
    """对每例唯一run发送已校验2.1输入，避免复用固定run污染真实数据库身份列。"""
    engine,scope,*_=case;events=[]
    request=RunRequest(schemaVersion='2.1',runId='control-'+scope.session_id,userId=scope.user_id,sessionId=scope.session_id,
        traceId='control-trace',query='取消',context={'conversationSource':{'sourceMessageId':'source-2',
            'conversationEpoch':scope.epoch,'turnSequence':2,'historyRecorded':True}})
    async def emit(kind,payload,status='running',**metadata):
        """只收集引擎真实事件，不模拟业务执行或成功终态。"""
        events.append(dict(kind=kind,payload=payload,status=status))
    asyncio.run(engine.execute(request,emit));return events


def test_explicit_cancel_commits_checkpoint_and_all_public_facts_once(repository):
    """取消不调用模型/工具，原文和终态须同一事务、同一工作版本；避免三次磁盘提交带来退化。"""
    case=cancel_case(repository);engine,scope,ledger,*_=case;commits=[]
    def committed(connection):
        """只观察本例SQLAlchemy引擎的真实COMMIT，不把线程计时或替身调用次数当事务证据。"""
        commits.append(True)
    hooks.listen(ledger.engine,'commit',committed)
    try:events=cancel(case)
    finally:hooks.remove(ledger.engine,'commit',committed)
    assert len(commits)==1,'明确取消的私有检查点与四条公开事实应只提交一次'
    assert engine.store.load('control-'+scope.session_id)['status']=='cancelled'
    with ledger.engine.connect() as connection:
        versions=connection.execute(select(ledger.events.c.accepted_version).where(
            ledger.events.c.scope_key==scope.key,ledger.events.c.source_id=='source-2')).scalars().all()
    assert versions==[2,2,2,2]
    assert [row.kind for row in ledger.load_snapshot(scope).events if row.turn_seq==2]==['user','pending','assistant','turn_closed']
    assert events[-1]['kind']=='run_completed' and case[4].calls==[] and case[5].calls==[]


def test_cancel_checkpoint_failure_rolls_back_public_cancel_facts(repository):
    """同事务的私有保存失败时不得留下公开取消成功；故障出口保留失败状态，且从未触发业务工具。"""
    case=cancel_case(repository);engine,scope,ledger,*_=case
    assert hasattr(engine,'_append_context_checkpoint'),'尚未实现私有/公开同事务追加入口'
    original=engine.store.save;injected=[]
    def save(state,**kwargs):
        """只在事务内私有保存时注入一次错误，后续失败检查点仍可真实保存。"""
        if kwargs.get('connection') is not None and not injected:
            injected.append(True);raise RuntimeError('synthetic-checkpoint-write-failure')
        return original(state,**kwargs)
    engine.store.save=save
    events=cancel(case)
    assert injected and events[-1]['kind']=='error'
    assert engine.store.load('control-'+scope.session_id)['status']=='failed'
    assert not any(row.kind=='assistant' and row.body.get('message')=='已取消本次操作' for row in ledger.load_snapshot(scope).events)
    assert any(row.kind=='user' and row.turn_seq==2 and row.body.get('text')=='取消' for row in ledger.load_snapshot(scope).events)
    assert case[4].calls==[]


def test_shared_connection_requires_an_active_transaction(repository):
    """新事务接口不允许调用方以自动提交连接绕开原子性；拒绝后原版本与等待状态不变。"""
    import pytest
    case=cancel_case(repository);engine,scope,ledger,*_=case
    with ledger.engine.connect() as connection:
        with pytest.raises(ValueError,match='活动事务'):
            engine.store.save(engine.store.load('control-'+scope.session_id),connection=connection)
        with pytest.raises(ValueError,match='活动事务'):
            ledger.append_events(scope,(),1,connection=connection)
    assert ledger.load_snapshot(scope).version==1 and engine.store.load('control-'+scope.session_id)['status']=='waiting_input'
