"""CC10并发开销回归：鉴权使用同一检查点，已知scope不空写，事件校验不占主事件循环。

依赖真实MySQL夹具及原取消入口；性能约束不能通过跳过CAS、原文、归属或终态持久化实现。
"""
import threading
import pytest
from sqlalchemy import create_engine,event as sql_hooks,select
from conversation.models import ConversationEvent
from tests.test_conversation_store import repository,event
from tests.test_context_control_transaction import cancel_case,cancel


def test_execute_uses_exact_snapshot_validated_by_authorize(repository):
    """两次读取之间检查点发生变化时，不能把未鉴权的第二份用户身份送入执行和保存。"""
    case=cancel_case(repository);engine,scope,*_=case
    load=engine.store.load;reads=[]
    def changing_load(run_id):
        """第一次返回本人快照，后续模拟另一写者更换内容，暴露检查与使用分离的竞争。"""
        state=load(run_id);reads.append(run_id)
        if len(reads)>1:state['userId']='another-synthetic-user'
        return state
    engine.store.load=changing_load
    cancel(case)
    saved=load('control-'+scope.session_id)
    assert saved['userId']==scope.user_id,'执行必须使用已通过归属/版本校验的同一检查点'


def test_existing_scope_does_not_issue_noop_scope_insert(repository):
    """已知非零版本仍按行锁和CAS追加，但不反复插入同一个scope制造空更新。"""
    store,scope,model=repository
    assert store.append_events(scope,(event(model),),0).status=='accepted'
    writes=[]
    def capture(connection,cursor,statement,parameters,context,executemany):
        """只记录作用于scope表的写操作，不输出正文参数或用户数据。"""
        if statement.lower().startswith('insert into conversation_scopes'):writes.append('scope_insert')
    sql_hooks.listen(store.engine,'before_cursor_execute',capture)
    try:result=store.append_events(scope,(event(model,source='source-2',turn=2),),1)
    finally:sql_hooks.remove(store.engine,'before_cursor_execute',capture)
    assert result.status=='accepted' and result.version==2
    assert not writes,'已知scope无需重复执行初始化空写'
    assert len(store.load_snapshot(scope).events)==2


def test_missing_nonzero_scope_does_not_reinitialize_old_identity(repository):
    """非零版本对应的scope已不存在时拒绝追加，不能自动重新建立旧epoch的空会话。"""
    store,scope,model=repository
    result=store.append_events(scope,(event(model),),1)
    assert result.status=='conflict' and result.reason=='scope_missing'
    with store.engine.connect() as connection:
        assert connection.execute(select(store.scopes.c.version).where(store.scopes.c.scope_key==scope.key)).first() is None


def test_event_construction_and_append_stay_off_the_event_loop(repository,monkeypatch):
    """公开事件的递归校验/序列化与追加处于受限工作线程，避免多会话阻塞主事件循环。"""
    case=cancel_case(repository);main=threading.get_ident();threads=[]
    class ObservedEvent(ConversationEvent):
        """只观察生产引擎实际构造位置，不替换数据库、原事件校验或追加结果。"""
        def __init__(self,**values):
            """保留父类完整校验并登记当前线程身份，不修改输入或输出。"""
            threads.append(threading.get_ident());super().__init__(**values)
    monkeypatch.setattr('conversation.models.ConversationEvent',ObservedEvent)
    cancel(case)
    assert threads and all(thread!=main for thread in threads),'事件递归校验不应占用主事件循环'
    assert len(set(threads))==1,'同批位置读取、事件构造和CAS应在同一受限工作线程完成'


def test_atomic_cancel_reuses_one_connection_for_position_and_commit(repository):
    """控制轮最多借一次鉴权连接和一次写事务连接，位置读取不能额外借连接或另行提交。"""
    case=cancel_case(repository);engine,scope,ledger,*_=case;checkouts=[]
    def checkout(connection,record,proxy):
        """实际池借用计数是并发资源约束，不以模拟函数调用数推断连接消耗。"""
        checkouts.append(record)
    sql_hooks.listen(ledger.engine,'checkout',checkout)
    try:events=cancel(case)
    finally:sql_hooks.remove(ledger.engine,'checkout',checkout)
    assert len(checkouts)==2,'位置读取与原子追加应共享同一连接和事务'
    assert events[-1]['status']=='cancelled'
    snapshot=ledger.load_snapshot(scope)
    assert snapshot.events[-1].kind=='turn_closed' and snapshot.version==2


def test_shared_position_requires_owned_active_transaction_and_does_not_commit(repository):
    """外来/未开始事务连接被拒绝；位置读取不提前提交，后续追加异常仍整体回滚。"""
    store,scope,model=repository
    with store.engine.connect() as idle:
        with pytest.raises(ValueError,match='同引擎活动事务'):store.load_append_position(scope,'source-1',connection=idle)
    foreign=create_engine(store.engine.url)
    try:
        with foreign.begin() as connection:
            with pytest.raises(ValueError,match='同引擎活动事务'):store.load_append_position(scope,'source-1',connection=connection)
    finally:foreign.dispose()
    with pytest.raises(RuntimeError,match='模拟后续保存失败'):
        with store.engine.begin() as connection:
            assert store.load_append_position(scope,'source-1',connection=connection)==(0,1)
            assert store.append_events(scope,(event(model),),0,connection=connection).status=='accepted'
            raise RuntimeError('模拟后续保存失败')
    assert store.load_snapshot(scope).version==0 and not store.load_snapshot(scope).events


def test_atomic_cancel_reads_events_and_summary_segments_in_one_roundtrip(repository):
    """原子取消最多两次实际SELECT；追加材料读取须同时给出版本、序号、事件和摘要。"""
    case=cancel_case(repository);_,scope,ledger,*_=case;reads=[]
    def capture(connection,cursor,statement,parameters,context,executemany):
        """仅计数实际数据库往返，不保存SQL参数或把本地函数次数误当网络开销。"""
        if statement.lstrip().upper().startswith('SELECT'):reads.append(statement)
    sql_hooks.listen(ledger.engine,'before_cursor_execute',capture)
    try:events=cancel(case)
    finally:sql_hooks.remove(ledger.engine,'before_cursor_execute',capture)
    assert len(reads)<=2,'追加准备必须合并版本、来源序号、事件和摘要，不能分别读取同一账本'
    snapshot=ledger.load_snapshot(scope)
    assert events[-1]['status']=='cancelled' and snapshot.version==2
    assert sum(row.kind=='user' and row.turn_seq==2 for row in snapshot.events)==1
    assert snapshot.events[-1].kind=='turn_closed'


def test_combined_history_read_preserves_committed_summary_and_rebuild(repository):
    """已存在真实摘要段时追加仍只用两次读取；来源哈希、边界和原始重建结果必须保留。"""
    from conversation.summary import closed_source
    from tests.test_conversation_summary import seed,response
    store,scope,model=seed(repository)
    original=closed_source(store.load_snapshot(scope),1,1,'policy-r1')
    job=store.enqueue_summary(scope,1,1,'policy-r1');claim=store.claim_summary('worker',scope=scope)
    assert store.commit_summary(job['job_id'],claim['lease_owner'],response(original))['status']=='committed'
    reads=[]
    def capture(connection,cursor,statement,parameters,context,executemany):
        """只覆盖追加阶段的读取；后续独立重建检查不能混入往返预算。"""
        if statement.lstrip().upper().startswith('SELECT'):reads.append(statement)
    sql_hooks.listen(store.engine,'before_cursor_execute',capture)
    try:result=store.append_events(scope,(event(model,source='source-3',turn=3),),2)
    finally:sql_hooks.remove(store.engine,'before_cursor_execute',capture)
    assert result.status=='accepted' and len(reads)<=2,'行锁后事件与摘要必须合并读取，不能跳过摘要'
    snapshot=store.load_snapshot(scope)
    assert snapshot.summary_through_seq==1 and snapshot.summaries[0]['source_hash']==original['source_hash']
    assert snapshot.summaries==store.rebuild_snapshot(scope).summaries
