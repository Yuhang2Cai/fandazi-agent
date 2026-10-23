"""真实MySQL锁范围回归：控制一个任务不能等待另一个账号/会话的轮次完成行。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import copy
import hashlib
import threading
import uuid

from sqlalchemy import event,select
from conversation.models import ConversationScope
from conversation.tasks import task_key
from tests.task_test_support import task_case
from service.models import RunRequest


def test_control_does_not_lock_unrelated_turn_primary_row(task_case):
    """固定另一scope行锁，真实暂停必须独立提交；防止全表扫描与完成索引更新交叉死锁。"""
    case=task_case;store=case['store'];table=store.turns;engine=store.engine
    suffix=str(uuid.uuid4());other_turn='0000-unrelated-'+suffix
    other_scope=ConversationScope(user_id='910099',session_id='unrelated-'+suffix,epoch='epoch-b')
    other_key=task_key(other_scope,'other-task-'+suffix)
    fence=copy.deepcopy(case['fence'])
    fence.update(scope={'userId':other_scope.user_id,'sessionId':other_scope.session_id,'conversationEpoch':other_scope.epoch},
                 conversationTaskId='other-task-'+suffix,turnId=other_turn,runId='other-run-'+suffix)
    assert other_key!=task_key(case['scope'],case['fence']['conversationTaskId'])
    # 最小合成轮次保持active_task_key等于自身task_key；只创建本例独占行，不修改已有数据。
    with engine.begin() as connection:
        connection.execute(table.insert().values(turn_id=other_turn,task_key=other_key,run_id=fence['runId'],
            request_hash='a'*64,fence=fence,source_evidence=None,owner='other-owner',state='running',
            lease_until=datetime.now(timezone.utc).replace(tzinfo=None)+timedelta(seconds=60),active_task_key=other_key,completion=None,submitted=False))
    entered=threading.Event();finished=threading.Event();plans=[]
    def observe(connection,cursor,statement,parameters,context,many):
        """确认控制线程已到达真实UPDATE，不能把线程未启动或前置缓慢误当行锁隔离。"""
        if statement.startswith('UPDATE agent_task_turn_receipts SET') and 'fenced' in parameters.values():
            # 对即将执行的原SQL取真实执行计划，不改查询或加FORCE INDEX掩盖扫描问题。
            plan=connection.exec_driver_sql('EXPLAIN '+statement,parameters).mappings().one()
            plans.append({'key':plan['key'],'rows':plan['rows']});entered.set()
    def control():
        """只执行原暂停命令一次，失败向测试传播，绝不自动重发或重试SQL。"""
        try:return store.apply_once(case['command'])
        finally:finished.set()
    held=engine.connect();transaction=held.begin();pool=ThreadPoolExecutor(max_workers=1);future=None
    try:
        held.execute(select(table).where(table.c.turn_id==other_turn).with_for_update()).one()
        event.listen(engine,'before_cursor_execute',observe)
        future=pool.submit(control)
        assert entered.wait(5),'控制必须实际到达轮次UPDATE，前置失败不能算锁隔离红测'
        assert finished.wait(2),'控制其他任务时不应等待无关账号和会话的轮次行锁'
        assert future.result(timeout=1)['status']=='checkpoint_saved'
        assert plans==[{'key':'active_task_key','rows':1}],'控制必须由唯一活动占位索引点查，而非跨scope扫描'
        # 暂停成功仍不得改动另一scope的占位、状态或结果。
        row=held.execute(select(table).where(table.c.turn_id==other_turn)).mappings().one()
        assert row['state']=='running' and row['active_task_key']==other_key and row['completion'] is None
    finally:
        # 先释放本例持有的无关行，再收束原控制线程，红测也不遗留锁或后台写入。
        transaction.rollback();held.close()
        if future is not None:future.result(timeout=10)
        pool.shutdown(wait=True);event.remove(engine,'before_cursor_execute',observe)
        with engine.begin() as connection:connection.execute(table.delete().where(table.c.turn_id==other_turn))


def test_control_commits_while_other_scope_completes_once(task_case):
    """固定另一真实轮次完成前已持主键锁的窗口，暂停和完成都必须恰好一次提交。"""
    from tests.test_task_checkpoints import completion
    from conversation.models import ConversationEvent
    case=task_case;store=case['store'];suffix=str(uuid.uuid4())
    scope=ConversationScope(user_id='910099',session_id='complete-other-'+suffix,epoch='epoch-c')
    source={'sourceMessageId':'source-'+suffix,'conversationEpoch':scope.epoch,'turnSequence':1,'historyRecorded':True}
    fence=copy.deepcopy(case['fence']);fence.update(scope={'userId':scope.user_id,'sessionId':scope.session_id,'conversationEpoch':scope.epoch},
        conversationTaskId='other-task-'+suffix,runId='other-run-'+suffix,turnId='0000-complete-'+suffix)
    admission={'fence':fence,'sourceMessageId':source['sourceMessageId'],'protocolVersion':'2.2',
               'admissionState':'admitted','mayExecuteTools':True,'commandId':None}
    request=RunRequest(schemaVersion='2.2',userId=scope.user_id,sessionId=scope.session_id,runId=fence['runId'],
        traceId='other-trace-'+suffix,query='合成门店查询',context={'conversationSource':source,'taskAdmission':admission})
    authority={'traceId':request.trace_id,'bodySha256':hashlib.sha256(request.query.encode()).hexdigest(),
               'source':source,'admission':admission,'completedResult':None}
    claimed=store.claim(request,authority);assert claimed['disposition']=='claimed'
    case['ledger'].append_events(scope,(ConversationEvent(source_id=source['sourceMessageId'],turn_seq=1,event_seq=0,
        run_id=request.run_id,trace_id=request.trace_id,kind='user',body={'text':request.query}),),0)
    other={'request':request,'fence':fence};raw=completion(other)
    reached=threading.Event();release=threading.Event();completed=threading.Event()
    def pause_before_completion(connection,cursor,statement,parameters,context,many):
        """只暂停本例完成UPDATE；此时生产complete已经按原锁序锁住自身scope/task/turn。"""
        if statement.startswith('UPDATE agent_task_turn_receipts SET') and 'completion' in parameters and fence['turnId'] in parameters.values():
            reached.set();assert release.wait(10),'并发完成屏障未释放'
    def complete_other():
        """真实完成只调用一次；同结果重复回读在并发结束后单独验证，不重复外部业务。"""
        try:store.complete(fence,claimed['owner'],raw)
        finally:completed.set()
    event.listen(store.engine,'before_cursor_execute',pause_before_completion)
    with ThreadPoolExecutor(max_workers=2) as pool:
        finishing=pool.submit(complete_other)
        try:
            assert reached.wait(5),'完成必须实际到达持锁的UPDATE边界'
            control=pool.submit(store.apply_once,case['command'])
            assert control.result(timeout=2)['status']=='checkpoint_saved','另一scope的完成不能阻塞本任务暂停'
            assert not completed.is_set(),'暂停提交应发生在另一完成事务仍停在屏障时'
        finally:
            release.set();finishing.result(timeout=10)
            event.remove(store.engine,'before_cursor_execute',pause_before_completion)
    # 原完成回执被完整持久化；重复提交只回同一结果，既不改内容，也不复活执行资格。
    store.complete(fence,claimed['owner'],raw)
    with store.engine.connect() as connection:
        row=connection.execute(select(store.turns).where(store.turns.c.turn_id==fence['turnId'])).mappings().one()
        assert row['state']=='completed' and row['active_task_key'] is None and row['completion']==raw
