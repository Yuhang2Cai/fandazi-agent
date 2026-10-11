"""CC-10无模型终态回归：私有检查点先落库，公开停点/答复/闭合用一次CAS原子追加。"""
import asyncio
from sqlalchemy import select
from tests.test_conversation_store import repository
from tests.test_context_execution import engine_case,run
from tests.test_context_interpretation import output
from service.models import RunRequest


def waiting_case(repository):
    """构造无凭证购买等待点，仅替代模型边界，业务及公开账本使用实际状态机与MySQL。"""
    case=engine_case(repository,'group_buy_order',output('purchase'));engine,scope,ledger,runs,*_=case
    runs.save(dict(runId='run-current',userId=scope.user_id,sessionId=scope.session_id,intent='group_buy_order',
        intentSchemaVersion='2.0',contextProtocolVersion='2.1',phase='dealId',slots={'operation':'purchase'},status='waiting_input'))
    return case


def test_cancel_terminal_facts_share_one_atomic_version(repository):
    """取消不调用模型/工具；用户事件先持久，三种终态事实同版本提交，避免四次事务拖慢控制路径。"""
    case=waiting_case(repository);events=run(case,'取消');engine,scope,ledger,runs,tools,model=case
    snapshot=ledger.load_snapshot(scope)
    assert [row.kind for row in snapshot.events]==['user','pending','assistant','turn_closed']
    with ledger.engine.connect() as connection:
        versions=connection.execute(select(ledger.events.c.accepted_version).where(ledger.events.c.scope_key==scope.key).order_by(ledger.events.c.event_seq)).scalars().all()
    assert versions==[1,2,2,2],'终态派生事实应一次CAS原子追加，而非每条重新读取/落库'
    assert runs.load('run-current')['status']=='cancelled' and events[-1]['status']=='cancelled'
    assert tools.calls==[] and model.calls==[]


def test_terminal_publication_observes_closed_ledger_and_saved_checkpoint(repository):
    """下游收到终态前公开闭合与私有状态均已提交，Spring立即结束流也不能中断闭合追加。"""
    case=waiting_case(repository);engine,scope,ledger,runs,*_=case;observed=[]
    request=RunRequest(schemaVersion='2.1',userId=scope.user_id,sessionId=scope.session_id,runId='run-current',traceId='trace',query='取消',
        context=dict(mode='confirm',confirmationAccepted=False,conversationSource=dict(sourceMessageId='source-1',conversationEpoch=scope.epoch,turnSequence=1,historyRecorded=True)))
    async def emit(kind,payload,status='running',**metadata):
        """模拟终态出口立即读取数据库，而非等待execute结束才核对，暴露先发后记的竞争。"""
        if kind=='run_completed':observed.append((runs.load('run-current')['status'],ledger.load_snapshot(scope).events[-1].kind))
    asyncio.run(engine.execute(request,emit))
    assert observed==[('cancelled','turn_closed')],'终态发送时账本仍未闭合'


def test_input_pause_is_closed_before_spring_receives_terminal(repository):
    """补槽也结束NDJSON，不能只优化完成状态而继续丢失待办停点的闭合。"""
    case=engine_case(repository,'deal_recommendation',output());engine,scope,ledger,runs,*_=case;observed=[]
    request=RunRequest(schemaVersion='2.1',userId=scope.user_id,sessionId=scope.session_id,runId='run-current',traceId='trace',query='查询',
        context=dict(mode='confirm',confirmationAccepted=False,conversationSource=dict(sourceMessageId='source-1',conversationEpoch=scope.epoch,turnSequence=1,historyRecorded=True)))
    async def emit(kind,payload,status='running',**metadata):
        """真实补槽终态出口即刻核对公开轮次闭合，不以execute最终返回代替时序。"""
        if kind=='input_required':observed.append(ledger.load_snapshot(scope).events[-1].kind)
    asyncio.run(engine.execute(request,emit))
    assert observed==['turn_closed'],'补槽发送时账本未闭合'


def test_remote_summary_is_durably_enqueued_before_terminal_publication(repository,monkeypatch):
    """远期摘要入队必须早于终态；Spring读到终态立即断流时，不能丢失唯一前台入队机会。"""
    from types import SimpleNamespace
    from tests.test_conversation_store import event
    case=waiting_case(repository);engine,scope,ledger,runs,*_=case;marks=[]
    # 三轮完整原始前缀保证第四轮有远期材料，不借来源缺口制造假摘要。
    prefix=tuple(item for turn in range(1,4) for item in (event(repository[2],source='source-'+str(turn),turn=turn),
        event(repository[2],source='source-'+str(turn),turn=turn,kind='turn_closed',seq=1,body={'status':'succeeded'})))
    ledger.append_events(scope,prefix,0)
    engine.summary_worker=SimpleNamespace(budget=SimpleNamespace(profile=SimpleNamespace(recent_turns=3)),model_parameters={})
    def enqueue(*args,**kwargs):
        """只截获模型队列边界，断言实际前台时序；不把此返回计为真实摘要执行证明。"""
        marks.append('queued');return {'status':'queued'}
    monkeypatch.setattr('conversation.summary.enqueue_remote_turns',enqueue)
    request=RunRequest(schemaVersion='2.1',userId=scope.user_id,sessionId=scope.session_id,runId='run-current',traceId='trace',query='取消',
        context=dict(mode='confirm',confirmationAccepted=False,conversationSource=dict(sourceMessageId='source-4',conversationEpoch=scope.epoch,turnSequence=4,historyRecorded=True)))
    async def emit(kind,payload,status='running',**metadata):
        """下游发布即核验入队，随后可能关闭连接并取消producer。"""
        if kind=='run_completed':assert marks==['queued'],'终态先发出导致摘要尚未持久入队'
    asyncio.run(engine.execute(request,emit))


def test_clarification_checkpoint_version_is_final_before_terminal_publication(repository):
    """澄清版本必须包含答复和闭合后再发追问；客户端即刻断流不能留下自增后已失效的候选。"""
    case=engine_case(repository,'store_info',output(confidence=.1));engine,scope,ledger,runs,*_=case;observed=[]
    request=RunRequest(schemaVersion='2.1',userId=scope.user_id,sessionId=scope.session_id,runId='run-current',traceId='trace',query='查询',
        context=dict(mode='confirm',confirmationAccepted=False,conversationSource=dict(sourceMessageId='source-1',conversationEpoch=scope.epoch,turnSequence=1,historyRecorded=True)))
    async def emit(kind,payload,status='running',**metadata):
        """检查点必须早于NDJSON终态更新，不能依赖execute在断连后的剩余代码。"""
        if kind=='input_required':observed.append(runs.load('run-current')['contextClarification']['context_version']==ledger.load_snapshot(scope).version)
    asyncio.run(engine.execute(request,emit))
    assert observed==[True],'发布追问时私有澄清版本尚未覆盖最终公开版本'
