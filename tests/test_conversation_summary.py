"""CC-06 摘要队列测试：真实 MySQL 的租约、有限重试、版本提交和重建边界。"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import asyncio,importlib
import pytest
from tests.test_conversation_store import repository,event
from tests.test_context_budget import profile


@pytest.fixture
def api():
    """缺模块时触发指定红测，数据库未配置不能冒充摘要实现通过。"""
    assert Path(__file__).resolve().parents[1].joinpath('conversation/summary.py').is_file(), 'CC-06 尚未实现持久摘要'
    return importlib.import_module('conversation.summary')


def seed(repository,turns=2):
    """每轮人工固定用户原文与关闭事件，一次事务提供确定版本。"""
    store,scope,m=repository
    rows=[]
    for turn in range(1,turns+1):
        rows.extend([event(m,source=f'source-{turn}',turn=turn,body={'text':f'原始第{turn}轮'},seq=0),
            event(m,source=f'source-{turn}',turn=turn,kind='turn_closed',body={'status':'succeeded'},seq=1)])
    store.append_events(scope,rows,0)
    return store,scope,m


def response(source):
    """只返回原始来源引用与线索文本，结构化事实始终由代码生成。"""
    return {'text':'保留原始线索，不承诺交易完成。','source_refs':source['source_refs']}


def test_closed_range_hash_and_persistent_idempotent_enqueue(api,repository):
    """相同范围跨仓库实例复用任务；源来自原始事件，不包含旧摘要。"""
    store,scope,m=seed(repository)
    source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1')
    assert len(source['events'])==2 and not any('summary' in row for row in source['events'])
    job=store.enqueue_summary(scope,1,1,'policy-r1')
    other=type(store)(store.engine)
    assert other.enqueue_summary(scope,1,1,'policy-r1')['job_id']==job['job_id']
    assert job['source_hash']==source['source_hash'] and job['expected_version']==1


def test_frontend_enqueue_only_closed_remote_turns_without_model_call(api,repository):
    """前台只登记近期之外的闭合原始轮次，不同步调用模型；重复检查幂等。"""
    from conversation import budget as module
    assert hasattr(api,'enqueue_remote_turns'),'CC-09 尚未接入远期摘要触发'
    store,scope,_=seed(repository,4);deployment=profile(module,window_tokens=200000,recent_turns=3)
    first=api.enqueue_remote_turns(store,scope,deployment,'context-intent13-r1')
    second=api.enqueue_remote_turns(store,scope,deployment,'context-intent13-r1')
    assert first['status']=='queued' and first['job']['from_seq']==first['job']['through_seq']==1
    assert first['job']['job_id']==second['job']['job_id'] and store.load_snapshot(scope).summary_through_seq==0


def test_summary_actual_parameters_are_budgeted_before_callback(api,repository):
    """摘要客户端额外参数也计入完整请求，不允许预算后追加未核算模型包装。"""
    from conversation import budget as module
    import inspect,json
    assert 'model_parameters' in inspect.signature(api.SummaryWorker).parameters,'CC-09 摘要实际包装尚未核算'
    store,scope,_=seed(repository);store.enqueue_summary(scope,1,1,'policy-r1');calls=[]
    async def invoke(request):
        """只替代模型边界，按真实原始片段回传引用用于完整事务校验。"""
        calls.append(request);source=json.loads(request['messages'][-1]['content']);return response(source)
    worker=api.SummaryWorker(store,profile(module,window_tokens=200000),invoke,scope=scope,
        model_parameters={'model':'synthetic-test','temperature':0,'stream':False})
    result=asyncio.run(worker.run_once())
    assert result['status']=='committed' and calls[0]['temperature']==0 and calls[0]['stream'] is False


def test_unclosed_or_gapped_range_not_queued(api,repository):
    """摘要不能覆盖开放轮或跳过输入，拒绝后边界仍为零。"""
    store,scope,m=repository
    store.append_events(scope,(event(m),),0)
    with pytest.raises(ValueError):store.enqueue_summary(scope,1,1,'policy-r1')
    with pytest.raises(ValueError):store.enqueue_summary(scope,1,2,'policy-r1')
    assert store.load_snapshot(scope).summary_through_seq==0


def test_two_workers_claim_only_one_and_expired_owner_cannot_commit(api,repository):
    """真实并发领取恰一胜者；租约到期后新领取令旧 owner 永久失效。"""
    store,scope,m=seed(repository)
    store.enqueue_summary(scope,1,1,'policy-r1')
    now=datetime.now(timezone.utc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims=list(pool.map(lambda owner:store.claim_summary(owner,scope=scope,now=now,lease_seconds=5),['worker-a','worker-b']))
    first=next(row for row in claims if row is not None);assert sum(row is not None for row in claims)==1
    second=store.claim_summary('worker-c',scope=scope,now=now+timedelta(seconds=6),lease_seconds=5)
    source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1')
    assert store.commit_summary(first['job_id'],first['lease_owner'],response(source),now=now+timedelta(seconds=6))['status']=='rejected'
    assert store.load_snapshot(scope).summary_through_seq==0
    assert store.commit_summary(second['job_id'],second['lease_owner'],response(source),now=now+timedelta(seconds=7))['status']=='committed'


def test_atomic_commit_preserves_exact_versions_and_later_append(api,repository):
    """摘要与边界在新版本一起可见；旧版本不变，后续事件和重建不能抹掉摘要。"""
    store,scope,m=seed(repository)
    source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1')
    job=store.enqueue_summary(scope,1,1,'policy-r1');claim=store.claim_summary('worker',scope=scope)
    result=store.commit_summary(job['job_id'],claim['lease_owner'],response(source))
    assert result=={'status':'committed','version':2}
    assert store.load_snapshot(scope,1).summary_through_seq==0
    snap=store.load_snapshot(scope);assert snap.summary_through_seq==1 and len(snap.summaries)==1
    duplicate=store.commit_summary(job['job_id'],claim['lease_owner'],response(source))
    assert duplicate['status']=='duplicate' and store.load_snapshot(scope).version==2
    store.append_events(scope,(event(m,source='source-3',turn=3),),2)
    assert store.load_snapshot(scope).summary_through_seq==1
    assert store.rebuild_snapshot(scope).summaries==store.load_snapshot(scope).summaries


def test_new_turn_or_late_source_invalidates_old_commit(api,repository):
    """生成期间追加新输入使旧版本提交拒绝；有限重试可重新基于最新工作版本生成。"""
    store,scope,m=seed(repository)
    source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1')
    job=store.enqueue_summary(scope,1,1,'policy-r1');claim=store.claim_summary('worker',scope=scope)
    store.append_events(scope,(event(m,source='source-3',turn=3),),1)
    result=store.commit_summary(job['job_id'],claim['lease_owner'],response(source))
    assert result['status']=='rejected' and result['reason']=='stale_version'
    assert store.load_snapshot(scope).summary_through_seq==0
    store.fail_summary(job['job_id'],claim['lease_owner'],'stale_version')
    retry=store.claim_summary('restart-worker',scope=scope);assert retry['expected_version']==2 and retry['attempts']==2


@pytest.mark.parametrize('case',['invalid_refs','private_field','invented_facts','too_long','empty_text'])
def test_invalid_generated_segment_does_not_advance(api,repository,case):
    """不可信模型输出不能改变结构化事实或覆盖边界，失败保留原始事件。"""
    store,scope,m=seed(repository)
    source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1')
    job=store.enqueue_summary(scope,1,1,'policy-r1');claim=store.claim_summary('worker',scope=scope);value=response(source)
    if case=='invalid_refs':value['source_refs']=['other-user:0']
    elif case=='private_field':value['token']='不应进入公开上下文'
    elif case=='invented_facts':value['facts']={'entity_id':'invented'}
    elif case=='too_long':value['text']='中文'*2000
    else:value['text']=''
    result=store.commit_summary(job['job_id'],claim['lease_owner'],value)
    assert result['status']=='rejected' and result['reason']=='invalid_summary'
    assert store.load_snapshot(scope).summary_through_seq==0 and len(store.load_snapshot(scope).events)==4


def test_restart_crash_and_three_attempt_limit(api,repository):
    """提交前进程退出只遗留租约；三次到期后不再调用模型，也不推进边界。"""
    store,scope,m=seed(repository);store.enqueue_summary(scope,1,1,'policy-r1')
    now=datetime.now(timezone.utc)
    for attempt in range(3):
        claim=type(store)(store.engine).claim_summary('restart',scope=scope,now=now+timedelta(seconds=attempt*6),lease_seconds=5)
        assert claim['attempts']==attempt+1
    assert store.claim_summary('last',scope=scope,now=now+timedelta(seconds=19),lease_seconds=5) is None
    assert store.load_snapshot(scope).summary_through_seq==0


def test_worker_uses_raw_budget_and_failed_model_finitely_retries(api,repository):
    """worker 只发送闭合原始事件；模型异常最多三次，错误正文不落库。"""
    from conversation import budget as module
    store,scope,m=seed(repository);store.enqueue_summary(scope,1,1,'policy-r1');calls=[]
    async def failing(request):
        """记录实际请求，模拟模型连接失败，异常正文含敏感占位不得记录。"""
        calls.append(request);raise RuntimeError('synthetic-private-error-body')
    worker=api.SummaryWorker(store,profile(module),failing,scope=scope)
    for _ in range(4):asyncio.run(worker.run_once())
    assert len(calls)==3 and store.load_snapshot(scope).summary_through_seq==0
    assert '原始第1轮' in str(calls[0]) and '原始第2轮' not in str(calls[0])


def test_inactive_epoch_cannot_commit(api,repository):
    """失活旧 epoch 不回灌，即使模型输出合法且有原租约。"""
    from sqlalchemy import update
    store,scope,m=seed(repository);source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1')
    job=store.enqueue_summary(scope,1,1,'policy-r1');claim=store.claim_summary('worker',scope=scope)
    with store.engine.begin() as db:db.execute(update(store.scopes).where(store.scopes.c.scope_key==scope.key).values(active=False))
    result=store.commit_summary(job['job_id'],claim['lease_owner'],response(source))
    assert result['status']=='rejected' and result['reason']=='epoch_inactive'
    assert store.load_snapshot(scope).summary_through_seq==0


def test_late_original_event_rejects_hash_and_invalidates_published_view(api,repository):
    """迟到来源先阻止未提交摘要；已发布片段也不得继续覆盖后来变化的原始范围。"""
    store,scope,m=seed(repository);source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1')
    job=store.enqueue_summary(scope,1,1,'policy-r1');claim=store.claim_summary('worker',scope=scope)
    late=event(m,source='source-1',turn=1,seq=2,kind='assistant',body={'text':'迟到公开事实'})
    store.append_events(scope,(late,),1)
    assert store.commit_summary(job['job_id'],claim['lease_owner'],response(source))['reason']=='source_changed'
    store.fail_summary(job['job_id'],claim['lease_owner'],'source_changed')
    newjob=store.enqueue_summary(scope,1,1,'policy-r1');assert newjob['job_id']!=job['job_id']
    newclaim=store.claim_summary('worker',scope=scope);changed=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1')
    assert store.commit_summary(newjob['job_id'],newclaim['lease_owner'],response(changed))['status']=='committed'
    published_version=store.load_snapshot(scope).version
    assert store.load_snapshot(scope).summary_through_seq==1
    store.append_events(scope,(event(m,source='source-1',turn=1,seq=3,kind='assistant',body={'text':'再次迟到'}),),published_version)
    assert store.load_snapshot(scope).summary_through_seq==0
    assert store.load_snapshot(scope,published_version).summary_through_seq==1


def test_worker_success_commits_once(api,repository):
    """合法输出提交一次，公开边界与段在同一版本可见。"""
    from conversation import budget as module
    import json
    store,scope,m=seed(repository);store.enqueue_summary(scope,1,1,'policy-r1')
    async def invoke(request):
        """替身只根据实际发送的原始来源回传引用，不提供业务事实。"""
        raw=json.loads(request['messages'][-1]['content']);return response(raw)
    worker=api.SummaryWorker(store,profile(module),invoke,scope=scope)
    assert asyncio.run(worker.run_once())['status']=='committed'
    assert store.load_snapshot(scope).summary_through_seq==1


def test_application_lifecycle_starts_and_cancels_explicit_worker(api):
    """实际 FastAPI 生命周期只启动显式 worker，关闭时取消并等待任务退出。"""
    from threading import Event
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from service.app import create_app
    started=Event();stopped=Event()
    class Worker:
        """生命周期替身，不模拟数据库领取或模型行为。"""
        async def run(self):
            """持续运行到应用取消，两个事件用于核对真实启动和关闭。"""
            started.set()
            try:await asyncio.Event().wait()
            finally:stopped.set()
    with TestClient(create_app(engine=SimpleNamespace(memory=None,summary_worker=Worker()))) as client:
        assert client.get('/internal/v2/health').status_code==200 and started.wait(3)
    assert stopped.wait(3)


def test_summary_over_budget_never_invokes_model(api,repository):
    """原始片段太大只留下有限失败任务，不能先压中层结果或越预算发请求。"""
    from conversation import budget as module
    store,scope,m=seed(repository);store.enqueue_summary(scope,1,1,'policy-r1');calls=[]
    async def invoke(request):
        """如果被调用即表明硬上限被绕过。"""
        calls.append(request);raise AssertionError('不应调用模型')
    worker=api.SummaryWorker(store,profile(module,window_tokens=700),invoke,scope=scope)
    result=asyncio.run(worker.run_once())
    assert result['reason']=='context_too_large' and calls==[] and store.load_snapshot(scope).summary_through_seq==0


def test_published_hash_rechecked_during_projection_without_database(api):
    """用确定的数据库返回值核对纯重放分支；不将此替身当 MySQL 并发证据。"""
    from conversation.models import ConversationScope,ConversationEvent,ContextSnapshot
    from conversation.store import ConversationStore
    scope=ConversationScope(user_id='synthetic',session_id='synthetic',epoch='synthetic')
    rows=[ConversationEvent(source_id='s',turn_seq=1,event_seq=i,run_id='r',trace_id='t',kind=kind,body={'text':'原始'}) for i,kind in enumerate(('user','turn_closed'))]
    original=ContextSnapshot(scope=scope,version=2,events=tuple(rows))
    source=api.closed_source(original,1,1,'policy-r1');segment={**api.validate_response(response(source),source),'committed_version':2}
    class Result:
        """仅模拟查询返回的不可变摘要段，不模拟事务或数据库锁。"""
        def execute(self,_statement):
            """忽略查询对象，因为本例只验证来源重放分支。"""
            return self
        def scalars(self):
            """对应 SQLAlchemy 结果的标量视图。"""
            return self
        def all(self):
            """返回唯一已发布片段。"""
            return [segment]
    store=object.__new__(ConversationStore)
    from sqlalchemy import Table,MetaData,Column,String,JSON
    store.summary_segments=Table('synthetic_segments',MetaData(),Column('scope_key',String),Column('segment',JSON))
    assert store._with_summaries(Result(),original).summary_through_seq==1
    late=ConversationEvent(source_id='s',turn_seq=1,event_seq=2,run_id='r',trace_id='t',kind='assistant',body={'text':'迟到'})
    changed=original.model_copy(update={'version':3,'events':tuple(rows+[late])})
    assert store._with_summaries(Result(),changed).summary_through_seq==0


def test_concurrent_enqueue_and_rollback_before_boundary_publish(api,repository):
    """并发入队只建一任务；结果段写入后发生异常须整事务回滚，再用原租约复验。"""
    from sqlalchemy import event as hooks,select
    store,scope,m=seed(repository)
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs=list(pool.map(lambda _:store.enqueue_summary(scope,1,1,'policy-r1'),range(4)))
    assert len({job['job_id'] for job in jobs})==1
    source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1');claim=store.claim_summary('worker',scope=scope)
    def fail_snapshot(_connection,_cursor,statement,parameters,_context,_many):
        """只在本例连接写快照时注入提交前崩溃，不影响其他进程或原始事件追加。"""
        if statement.startswith('INSERT INTO conversation_snapshots'):raise RuntimeError('synthetic-before-commit')
    hooks.listen(store.engine,'before_cursor_execute',fail_snapshot)
    try:
        with pytest.raises(RuntimeError,match='synthetic-before-commit'):store.commit_summary(claim['job_id'],claim['lease_owner'],response(source))
    finally:hooks.remove(store.engine,'before_cursor_execute',fail_snapshot)
    assert store.load_snapshot(scope).summary_through_seq==0 and store.load_snapshot(scope).version==1
    with store.engine.connect() as db:
        assert db.execute(select(store.summary_segments).where(store.summary_segments.c.job_id==claim['job_id'])).first() is None
    assert store.commit_summary(claim['job_id'],claim['lease_owner'],response(source))['status']=='committed'


def test_correction_after_summary_keeps_current_fact_and_immutable_old_segment(api,repository):
    """摘要不重写，但当前纠正应屏蔽旧摘要的失效数量；前台仍按硬预算渲染。"""
    from tests.test_conversation_facts import candidate
    from conversation.budget import ModelBudget
    from conversation import budget as module
    from conversation.context import build_view
    from conversation.models import canonical
    store,scope,m=repository;query='购买一份'
    rows=[event(m,body={'text':query}),event(m,kind='constraint',seq=1,body={'candidate':candidate(query,'quantity',1)}),event(m,kind='turn_closed',seq=2,body={'status':'succeeded'})]
    store.append_events(scope,rows,0);old=store.load_snapshot(scope).constraints[0]
    assert old['status']=='active'
    source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1');job=store.enqueue_summary(scope,1,1,'policy-r1');claim=store.claim_summary('worker',scope=scope)
    value=response(source);value['text']='旧线索：购买一份。'
    store.commit_summary(job['job_id'],claim['lease_owner'],value)
    changed='购买两份';corrected=candidate(changed,'quantity',2);corrected.update(operation='replace',supersedes=old['fact_id'])
    rows=[event(m,source='source-2',turn=2,body={'text':changed}),
        event(m,source='source-2',turn=2,kind='correction',seq=1,body={'candidate':corrected}),
        event(m,source='source-2',turn=2,kind='turn_closed',seq=2,body={'status':'succeeded'})]
    store.append_events(scope,rows,2);snap=store.load_snapshot(scope)
    assert snap.summaries[0]['text']=='旧线索：购买一份。'
    view=build_view(snap,'继续','purchase',ModelBudget(profile(module),intent='group_buy_order'))
    assert view['measurement']['fits'] and '旧线索：购买一份。' not in canonical(view['messages'])
    assert view['facts']['constraints'][0]['value']==2


def test_structured_pending_and_entity_index_stay_authoritative(api,repository):
    """摘要文字不能覆盖原始未完成状态；提交后实体索引的工作版本仍与快照一致。"""
    from sqlalchemy import select
    from conversation.facts import public_tool_result
    from tests.test_agent_service_api import Tools
    store,scope,m=seed(repository)
    tool=public_tool_result('list_user_vouchers',{'vouchers':Tools().vouchers},'source-1:2',1)
    store.append_events(scope,(event(m,kind='tool_result',seq=2,body=tool),
        event(m,kind='pending',seq=3,body={'run_id':'synthetic-run','phase':'waiting_input','goal_complete':False,'source_refs':['source-1:3']})),1)
    source=api.closed_source(store.load_snapshot(scope),1,1,'policy-r1');store.enqueue_summary(scope,1,1,'policy-r1');claim=store.claim_summary('worker',scope=scope)
    assert store.commit_summary(claim['job_id'],claim['lease_owner'],response(source))['status']=='committed'
    snap=store.load_snapshot(scope)
    assert snap.summaries[0]['facts']['pending'][0]['goal_complete'] is False
    with store.engine.connect() as db:
        versions=db.execute(select(store.entities.c.version).where(store.entities.c.scope_key==scope.key)).scalars().all()
    assert versions and set(versions)=={snap.version}
