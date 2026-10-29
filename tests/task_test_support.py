"""AG03组件测试专用真实MySQL装配：独占本任务13326，合成身份及明确Spring回读替身。

凭证仅从用户已授权的忽略目录配置读取，测试输出不包含URL密码或私有业务正文。
"""
import json
import os
import uuid
from pathlib import Path
import pytest
from sqlalchemy import create_engine,URL,text
from conversation.models import ConversationScope,ConversationEvent
from service.models import RunRequest


@pytest.fixture
def task_case():
    """每例新scope/task/run/turn，使用MySQL8事务，不使用SQLite模拟锁。"""
    configured=os.getenv('AG03_TASK_MYSQL_CONFIG')
    if not configured:pytest.skip('未配置本任务MySQL，未运行事务验收')
    # 历史默认仍为13326；新任务必须显式登记预期私有端口并与凭据文件一致，不能误用另一任务实例。
    expected_port=int(os.getenv('AG03_TASK_MYSQL_PORT','13326'))
    values=json.loads(Path(configured).read_text(encoding='utf-8'));assert values['port']==expected_port
    engine=create_engine(URL.create('mysql+pymysql',username=values['user'],password=values['password'],host='127.0.0.1',port=expected_port,database='dianping_intent',query={'charset':'utf8mb4'}),pool_pre_ping=True)
    with engine.connect() as c:assert str(c.execute(text('SELECT VERSION()')).scalar()).startswith('8.')
    from service.state import MySqlRunStore
    from conversation.store import ConversationStore
    from conversation.task_store import TaskStore
    from conversation.tasks import digest
    runs=MySqlRunStore(engine);ledger=ConversationStore(engine);store=TaskStore(runs,ledger);uid=str(uuid.uuid4())
    scope=ConversationScope(user_id='910001',session_id='task-session-'+uid,epoch='epoch-a')
    wire_scope=dict(userId=scope.user_id,sessionId=scope.session_id,conversationEpoch=scope.epoch)
    source=dict(sourceMessageId='source-'+uid,conversationEpoch=scope.epoch,turnSequence=1,historyRecorded=True)
    fence=dict(scope=wire_scope,conversationTaskId='task-'+uid,runId='run-'+uid,turnId='turn-'+uid,focusVersion=0,taskVersion=2,executionGeneration=1)
    admission=dict(fence=fence,sourceMessageId=source['sourceMessageId'],protocolVersion='2.2',admissionState='admitted',mayExecuteTools=True,commandId=None)
    request=RunRequest(schemaVersion='2.2',userId=scope.user_id,sessionId=scope.session_id,runId=fence['runId'],traceId='trace-'+uid,query='申请退款',context=dict(conversationSource=source,taskAdmission=admission))
    import hashlib
    authoritative=dict(traceId=request.trace_id,bodySha256=hashlib.sha256(request.query.encode()).hexdigest(),source=source,admission=admission,completedResult=None)
    accepted=store.claim(request,authoritative);assert accepted['disposition']=='claimed'
    state=dict(runId=request.run_id,userId=request.user_id,sessionId=request.session_id,intentSchemaVersion='2.0',contextProtocolVersion='2.2',
        intent='refund_after_sale',phase='reason',status='waiting_input',slots={'voucherId':'synthetic-voucher'},conversationSource=source,
        completedTasks={'first-write':{'refundId':'synthetic-refund'}},taskNodeTools={'first-write':'request_refund'})
    ledger.append_events(scope,(ConversationEvent(source_id=source['sourceMessageId'],turn_seq=1,event_seq=0,run_id=request.run_id,trace_id=request.trace_id,kind='user',body={'text':request.query}),),0)
    state['checkpointVersion']=store.save_checkpoint(fence,accepted['owner'],state)
    command=dict(schemaVersion='2.2',commandId='control-'+uid,scope=wire_scope,action='pause',decision='apply',focusVersion=1,
        targets=[dict(conversationTaskId=fence['conversationTaskId'],runId=request.run_id,expectedTaskVersion=3,expectedGeneration=2,checkpointRef=request.run_id)],sourceMessageId='control-source-'+uid)
    yield dict(store=store,runs=runs,ledger=ledger,scope=scope,fence=fence,request=request,authoritative=authoritative,owner=accepted['owner'],state=state,command=command)
    engine.dispose()
