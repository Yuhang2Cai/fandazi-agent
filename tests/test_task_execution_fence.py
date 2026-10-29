"""TL-05工具传输门禁：2.2只能走有完整栅栏的v2路径，旧请求字节行为独立保留。"""
import asyncio
import json
import httpx
from service.spring_client import SpringToolClient
from service.models import RunRequest
from tests.test_task_lifecycle_protocol import v22_request
from tests.task_test_support import task_case
from conversation.tasks import TaskConflict,TaskFenced
import copy
import uuid
import hashlib
import pytest


def test_task_request_must_send_v2_fence_without_legacy_fallback():
    """S17：记录实际HTTP请求，不能只检查客户端返回值或把旧入口成功当新链路通过。"""
    received=[]
    def answer(request):
        # 明确模拟具备知识交付能力的新Spring；只测传输，不声称调用真实业务数据库。
        received.append((request.url.path,json.loads(request.content)))
        return httpx.Response(200,headers={'X-Knowledge-Authority':'delivery-v1'},json={'schemaVersion':'2.0' if request.url.path.startswith('/internal/v2/') else '1.1','ok':True,'data':{'faqs':[]},'error':None})
    request=RunRequest.model_validate(v22_request());client=SpringToolClient('http://synthetic.invalid','synthetic-ag03-client-hmac-secret-32-characters',httpx.MockTransport(answer))
    assert asyncio.run(client.invoke('query_faq',{'question':'合成查询'},request,'faq-node',4))=={'faqs':[]}
    path,body=received[0];assert path=='/internal/v2/tools/query_faq','2.2不得发送无栅栏v1工具'
    assert body['schemaVersion']=='2.0' and body['taskFence']==request.context['taskAdmission']['fence']
    assert body['idempotencyKey']==request.run_id+':faq-node:4' and len(received)==1


def runtime_case(c,*,drop_completion=False,pause_in_model=False):
    """真实Agent MySQL与原RunEngine；明确Spring/模型/工具替身只测执行协调，不冒称在线业务。"""
    from conversation.task_control import TaskRuntime
    from service.engine import RunEngine
    from types import SimpleNamespace
    raw=v22_request();suffix=str(uuid.uuid4());raw.update(runId='runtime-run-'+suffix,traceId='runtime-trace-'+suffix,query='合成平台帮助')
    source=raw['context']['conversationSource'];source.update(sourceMessageId='runtime-source-'+suffix,conversationEpoch='runtime-epoch',turnSequence=1)
    fence=raw['context']['taskAdmission']['fence'];fence.update(conversationTaskId='runtime-task-'+suffix,runId=raw['runId'],turnId='runtime-turn-'+suffix,taskVersion=2,executionGeneration=1,focusVersion=0)
    fence['scope'].update(sessionId='runtime-session-'+suffix,conversationEpoch=source['conversationEpoch']);raw['sessionId']=fence['scope']['sessionId'];raw['context']['taskAdmission']['sourceMessageId']=source['sourceMessageId']
    request=RunRequest.model_validate(raw)
    class Authority:
        """明确回读/丢回执替身，不访问真实Spring；真实Java HTTP验收另计。"""
        def __init__(self):self.completion=None;self.posts=0
        async def admission(self,request):
            admission=copy.deepcopy(raw['context']['taskAdmission'])
            if self.completion is not None:admission.update(admissionState='completed',mayExecuteTools=False)
            return dict(schemaVersion='2.2',traceId=raw['traceId'],bodySha256=hashlib.sha256(raw['query'].encode()).hexdigest(),source=copy.deepcopy(source),admission=admission,completedResult=copy.deepcopy(self.completion))
        async def complete(self,request,completion):
            self.posts+=1;self.completion=copy.deepcopy(completion)
            if drop_completion and self.posts==1:raise TaskConflict('合成完成回执丢失')
            assert completion==self.completion;return copy.deepcopy(completion)
    class Classifier:
        """固定分类返回faq；指定晚响应场景在模型结果返回前提交真实本地控制。"""
        calls=0
        def decide(self,query,trace,**kwargs):
            self.calls+=1
            if pause_in_model:
                command=dict(schemaVersion='2.2',commandId='during-model-'+suffix,scope=fence['scope'],action='pause',decision='apply',focusVersion=1,
                    targets=[dict(conversationTaskId=fence['conversationTaskId'],runId=fence['runId'],expectedTaskVersion=3,expectedGeneration=2,checkpointRef=fence['runId'])],sourceMessageId='model-control-'+suffix)
                assert c['store'].apply_once(command)['status']=='checkpoint_saved'
            return SimpleNamespace(intent='faq')
    class Tools:
        """只记录本组件实际工具发送，不用此计数声称真实业务执行。"""
        def __init__(self):self.calls=[]
        async def invoke(self,name,payload,request,node,version):
            # 本夹具验证成功完成后的补交幂等，须给出完整合成知识；空知识的正确行为已是追问。
            self.calls.append((name,payload,node,version));return {'faqs':[{'id':'synthetic-task-rule','question':'合成平台帮助','answer':'仅用于组件补交的完整合成规则。'}]}
    authority=Authority();classifier=Classifier();tools=Tools();runtime=TaskRuntime(c['store'],authority,enabled=True)
    engine=RunEngine(classifier,None,tools,c['runs'],conversation_store=c['ledger'],task_runtime=runtime)
    return engine,request,authority,classifier,tools


def test_late_model_completion_does_not_dispatch_next_tool(task_case):
    """S11：原真实引擎模型返回前控制已落MySQL，晚intent结果不能推进任何工具或完成投影。"""
    engine,request,authority,classifier,tools=runtime_case(task_case,pause_in_model=True);events=[]
    async def emit(*args,**kwargs):events.append(args)
    with pytest.raises(TaskFenced):asyncio.run(engine.execute(request,emit))
    assert classifier.calls==1 and tools.calls==[] and events==[] and authority.posts==0
    assert task_case['runs'].load(request.run_id)['slots']=={}


def test_completed_result_retry_resubmits_without_workflow_or_tool(task_case):
    """S25：首次完整结果本地持久后Spring回执丢失，重试补交同结果/eventId，模型与工具各一次。"""
    engine,request,authority,classifier,tools=runtime_case(task_case,drop_completion=True);events=[]
    async def emit(kind,payload,status='running',**metadata):events.append(metadata['task_event'])
    with pytest.raises(TaskConflict,match='回执丢失'):asyncio.run(engine.execute(request,emit))
    original=copy.deepcopy(authority.completion);assert original is not None and events==[]
    # 新HTTP对象不携带进程内认领；必须通过持久turn完成记录恢复。
    retry=RunRequest.model_validate(request.model_dump(by_alias=True));asyncio.run(engine.execute(retry,emit))
    assert authority.posts==2 and classifier.calls==1 and len(tools.calls)==1
    assert events==original['result']['events'] and all(row['schemaVersion']=='2.2' for row in events)


def test_fresh_preparation_version_is_saved_before_reuse_or_send(task_case):
    """S05：同逻辑重试保持键；新恢复准备先持久换版本，不能回读旧报价缓存冒称重查。"""
    from conversation.task_control import TaskRuntime,refresh_checkpoint
    c=task_case
    class Authority:
        async def admission(self,request):return c['authoritative']
    runtime=TaskRuntime(c['store'],Authority(),enabled=True)
    async def exercise():
        # 直接注入本测试真实持久认领；不会伪造Spring线上受理结论。
        token=runtime.current.set(dict(request=c['request'],fence=c['fence'],owner=c['owner'],save_lock=asyncio.Lock(),action_lock=asyncio.Lock()))
        try:
            state=copy.deepcopy(c['state']);version=await runtime.action_version(state,'quote','create_purchase_quote',{'dealId':'synthetic-deal','quantity':2})
            assert version==1 and c['runs'].load(c['request'].run_id)['taskActions']['quote']['version']==1
            assert await runtime.action_version(state,'quote','create_purchase_quote',{'dealId':'synthetic-deal','quantity':2})==1
            restored=refresh_checkpoint(state,2);assert restored['actionVersion']==2
            assert restored['slots']==state['slots'] and 'prepared' not in restored
        finally:runtime.current.reset(token)
    asyncio.run(exercise())


def test_restore_preserves_completed_write_result_and_rejects_uncertain():
    """S14：DAG节点保存前崩溃仍用已提交回执恢复完成写；不明写不能换版本继续。"""
    from conversation.task_control import refresh_checkpoint
    state=dict(status='waiting_confirmation',phase='confirmation',action='submit_complaint',summary={'resourceId':'general'},slots={'reason':'原原因'},actionVersion=4,
        plan={'tasks':[dict(task_id='refund-write',tool='request_refund'),dict(task_id='complaint-write',tool='submit_complaint')]},completedTasks={},
        taskActions={'refund-write':dict(tool='request_refund',outcome='committed',result={'refundId':'synthetic-refund','confirmationGrantId':'synthetic-old-private'})},prepared={'confirmationGrantId':'synthetic-private'})
    restored=refresh_checkpoint(state,3);assert restored['completedTasks']=={'refund-write':{'refundId':'synthetic-refund'}}
    assert restored['actionVersion']==5 and restored['slots']==state['slots'] and 'prepared' not in restored
    with pytest.raises(TaskConflict,match='写入结果'):refresh_checkpoint({**state,'inFlightWrite':'original-write'},3)


def test_composite_purchase_crash_after_write_restores_original_payment_not_order():
    """S14/S15：建单回执已保存但支付停点尚未来得及保存，恢复必须定位原订单支付，不能卡住或再次建单。"""
    from conversation.task_control import refresh_checkpoint
    state=dict(status='waiting_confirmation',phase='confirmation',action='create_group_buy_order',summary={'resourceId':'synthetic-quote'},waitingTaskId='create',slots={},
        plan={'tasks':[dict(task_id='quote',tool='create_purchase_quote',depends_on=[]),dict(task_id='create',tool='create_group_buy_order',depends_on=['quote']),dict(task_id='pay',tool='pay_mock_order',depends_on=['create'])]},
        completedTasks={'quote':{'quoteId':'synthetic-quote','confirmationGrantId':'old-private'}},
        taskActions={'create':dict(tool='create_group_buy_order',outcome='committed',result={'orderId':'original-order','status':'PENDING_PAYMENT','paymentConfirmationGrantId':'old-payment-private'})})
    value=refresh_checkpoint(state,3)
    assert value.get('paymentResumeOrderId')=='original-order' and value['waitingTaskId']=='pay','必须恢复原订单支付停点'
    assert 'quote' in value['completedTasks'] and 'confirmationGrantId' not in value['completedTasks']['quote']


def resumed_request(c):
    """模拟明确Spring暂停/恢复提交后的下一普通轮次，提供新的可信来源/trace，不伪造业务授权。"""
    c['store'].apply_once(c['command']);control=copy.deepcopy(c['command']);control.update(commandId='resume-'+control['commandId'],action='resume',focusVersion=2)
    control['targets'][0].update(expectedTaskVersion=4,expectedGeneration=3);assert c['store'].apply_once(control)['status']=='checkpoint_saved'
    raw=c['request'].model_dump(by_alias=True);raw.update(traceId='resume-trace',query='继续')
    source=raw['context']['conversationSource'];source.update(sourceMessageId='resume-source-'+str(uuid.uuid4()),turnSequence=2)
    admission=raw['context']['taskAdmission'];admission.update(sourceMessageId=source['sourceMessageId']);admission['fence'].update(turnId='resume-turn-'+str(uuid.uuid4()),taskVersion=4,executionGeneration=3,focusVersion=2)
    authority=copy.deepcopy(c['authoritative']);authority.update(traceId=raw['traceId'],bodySha256=hashlib.sha256(raw['query'].encode()).hexdigest(),source=copy.deepcopy(source),admission=copy.deepcopy(admission))
    return RunRequest.model_validate(raw),authority


def test_resume_waiting_input_only_displays_original_field_without_filling_continue(task_case):
    """S02/S04：恢复原因等待点，不调用模型/工具，不把“继续”保存为退款原因。"""
    from service.engine import RunEngine
    from conversation.task_control import TaskRuntime
    c=task_case;request,authority=resumed_request(c)
    class Authority:
        def __init__(self):self.completed=None
        async def admission(self,request):return authority
        async def complete(self,request,completion):self.completed=completion;return completion
    boundary=Authority();runtime=TaskRuntime(c['store'],boundary,enabled=True);engine=RunEngine(None,None,None,c['runs'],conversation_store=c['ledger'],task_runtime=runtime);seen=[]
    async def emit(kind,payload,status='running',**kwargs):seen.append((kind,payload))
    asyncio.run(engine.execute(request,emit))
    assert seen[-1][0]=='input_required' and seen[-1][1]['inputKey']=='reason'
    assert c['runs'].load(request.run_id)['slots']=={'voucherId':'synthetic-voucher'} and boundary.completed['result']['status']=='waiting_input'


def test_resume_preparation_new_version_is_persisted_before_http(task_case):
    """新恢复后的实际SQL检查点先出现新动作版本；同次逻辑重试只回同版本，不再推进。"""
    from conversation.task_control import TaskRuntime,refresh_checkpoint
    c=task_case;state=copy.deepcopy(c['state']);state.update(actionVersion=1,taskActions={'quote':dict(tool='create_purchase_quote',fingerprint=__import__('conversation.tasks',fromlist=['digest']).digest(['create_purchase_quote',{'dealId':'synthetic-deal'}]),generation=1,version=1,outcome='committed')})
    state['checkpointVersion']=c['store'].save_checkpoint(c['fence'],c['owner'],state)
    request,authority=resumed_request(c);accepted=c['store'].claim(request,authority)
    class Authority:
        async def admission(self,request):return authority
    runtime=TaskRuntime(c['store'],Authority(),enabled=True)
    async def exercise():
        token=runtime.current.set(dict(request=request,fence=request.context['taskAdmission']['fence'],owner=accepted['owner'],save_lock=asyncio.Lock(),action_lock=asyncio.Lock()))
        try:
            restored=refresh_checkpoint(c['runs'].load(request.run_id),3);await runtime.save(restored)
            assert await runtime.action_version(restored,'quote','create_purchase_quote',{'dealId':'synthetic-deal'})==2
            assert c['runs'].load(request.run_id)['taskActions']['quote']['version']==2
            assert await runtime.action_version(restored,'quote','create_purchase_quote',{'dealId':'synthetic-deal'})==2
        finally:runtime.current.reset(token)
    asyncio.run(exercise())


def test_versioned_http_run_replays_original_ndjson_after_persistent_completion(task_case):
    """实际ASGI JWT→持久认领→原引擎→完成补交→NDJSON，重试发送相同事件且模型/工具不再调用。"""
    from fastapi.testclient import TestClient
    from service.app import create_app
    from tests.test_task_control_store import KEY,headers
    engine,request,authority,classifier,tools=runtime_case(task_case)
    with TestClient(create_app(engine=engine,internal_secret=KEY)) as client:
        first=client.post('/internal/v2/agent/runs',headers=headers(),json=request.model_dump(by_alias=True));assert first.status_code==200
        events=[json.loads(line) for line in first.text.splitlines()]
        assert events[-1]['eventType']=='run_completed' and events[-1]['status']=='succeeded'
        assert all(row['taskContext']['turnId']==request.context['taskAdmission']['fence']['turnId'] for row in events)
        replay=client.post('/internal/v2/agent/runs',headers=headers(),json=request.model_dump(by_alias=True));assert replay.status_code==200
        assert replay.text==first.text and classifier.calls==1 and len(tools.calls)==1


def test_task_settings_default_off_and_missing_context_dependencies_rejected(tmp_path):
    """新功能默认不开启；仅改任务开关不能绕过原AG02采集/注入/绑定前置。"""
    from conversation.task_settings import load_task_settings
    context={'features':{key:False for key in ('collect_events','inject_context','deterministic_binding','model_binding')}}
    assert load_task_settings(context)['task_lifecycle']['enabled'] is False
    config=tmp_path/'task.yaml';config.write_text('version: ag03-r2\ntask_lifecycle:\n  enabled: true\n',encoding='utf-8')
    with pytest.raises(ValueError,match='AG02'):load_task_settings(context,config)
    assert load_task_settings({'features':{key:True for key in context['features']}},config)['task_lifecycle']['enabled'] is True


def test_disabled_runtime_rejects_unknown_task_before_claim(task_case):
    """关闭新建时未知2.2任务明确503；不因为请求含合法结构就初始化新执行认领。"""
    from fastapi import HTTPException
    engine,request,authority,classifier,tools=runtime_case(task_case);engine.task_runtime.enabled=False
    with pytest.raises(HTTPException) as failure:asyncio.run(engine.authorize(request))
    assert failure.value.status_code==503 and classifier.calls==0 and tools.calls==[]
    assert task_case['runs'].load(request.run_id) is None
