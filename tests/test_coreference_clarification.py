"""CC-07 澄清状态测试：候选和范围冻结，答案不覆盖退款原因或原业务阶段。"""
from pathlib import Path
import importlib
import copy
import pytest
from tests.test_coreference_rules import snapshot,entity
from tests.test_conversation_store import repository


@pytest.fixture
def api():
    """指定缺模块断言作为红测，模型、网络与数据库不是本组的替身验收对象。"""
    assert Path(__file__).resolve().parents[1].joinpath('conversation/clarification.py').is_file(), 'CC-07 尚未实现独立澄清'
    return importlib.import_module('conversation.clarification')


def state():
    """原任务正在等待退款原因，已有对象和私有准备信息不得进入公开候选。"""
    return dict(runId='original-run',userId='synthetic',sessionId='session',phase='reason',status='waiting_input',
        slots={'voucherId':'voucher-a'},prepared={'confirmationGrantId':'synthetic-private'})


def test_freeze_and_answer_preserve_phase_and_slots(api):
    """选择只填独立绑定，不把第二个原句存成 reason，也不增加确认授权。"""
    snap=snapshot([entity('voucher','voucher-a'),entity('voucher','voucher-b')]);original=state();before=copy.deepcopy(original)
    waiting=api.begin(original,snap,list(snap.entities),'指的是哪张团购券？')
    assert original==before and waiting['phase']=='reason' and waiting['slots']==before['slots']
    assert 'synthetic-private' not in str(waiting['contextClarification'])
    result=api.answer(waiting,snap,'第二个')
    assert result['status']=='resolved' and result['binding']['resource_id']=='voucher-b'
    assert result['state']['phase']=='reason' and result['state']['slots']==before['slots']
    assert not result['state'].get('confirmationAccepted')


@pytest.mark.parametrize('case',['scope','epoch','run','version','ordinal','foreign_id'])
def test_invalid_clarification_answer_keeps_waiting(api,case):
    """跨用户/epoch/run、失效版本、越界或候选外答案不能填槽，保留原澄清与 phase。"""
    snap=snapshot([entity('voucher','voucher-a')]);waiting=api.begin(state(),snap,list(snap.entities),'选哪张？')
    current=snap;query='第一个'
    if case=='scope':current=snap.model_copy(update={'scope':snap.scope.model_copy(update={'user_id':'other'})})
    elif case=='epoch':current=snap.model_copy(update={'scope':snap.scope.model_copy(update={'epoch':'new'})})
    elif case=='run':waiting['runId']='other-run'
    elif case=='version':current=snap.model_copy(update={'version':6})
    elif case=='ordinal':query='第九个'
    else:query='voucher-foreign'
    result=api.answer(waiting,current,query)
    assert result['status'] in {'invalid','expired'} and result['state']['phase']=='reason'
    assert result['state'].get('contextClarification') and 'reason' not in result['state']['slots']


def test_plain_confirmation_does_not_resolve_or_authorize(api):
    """就这个没有可信候选选择时继续追问，解析层不能自行生成确认布尔。"""
    snap=snapshot([entity('voucher','voucher-a'),entity('voucher','voucher-b')])
    waiting=api.begin(state(),snap,list(snap.entities),'选哪张？')
    result=api.answer(waiting,snap,'就这个')
    assert result['status']=='invalid' and result['binding'] is None


def test_boolean_reference_version_rejected(api):
    """布尔 True 不等同澄清版本 1，直接模块调用也须保持严格整数边界。"""
    snap=snapshot([entity('voucher','voucher-a')]);waiting=api.begin(state(),snap,list(snap.entities),'选哪张？')
    frozen=waiting['contextClarification'];reference={key:frozen[key] for key in ('clarificationId','version','presentationId')}
    reference.update(version=True,ordinal=1)
    assert api.answer(waiting,snap,'选中',reference)['status']=='invalid'


def engine_case(repository,intent='refund_after_sale',phase='reason'):
    """真实账本/状态机配合明确的模型和工具替身，私有凭证仅为合成测试占位。"""
    from conversation.models import ConversationEvent
    from conversation.facts import public_tool_result
    from conversation.resolver import resolve
    from service.engine import RunEngine
    from tests.test_agent_service_api import MemoryStore,Tools,Classifier,Extractor
    store,scope,m=repository;tools=Tools();runs=MemoryStore()
    body=public_tool_result('list_user_vouchers',{'vouchers':tools.vouchers},'source-1:1',1)
    rows=[ConversationEvent(source_id='source-1',turn_seq=1,event_seq=i,run_id='original-run',trace_id='trace',kind=kind,body=value)
        for i,(kind,value) in enumerate((('user',{'text':'历史查询团购券'}),('tool_result',body),('turn_closed',{'status':'succeeded'})))]
    store.append_events(scope,rows,0)
    original=dict(runId='original-run',userId=scope.user_id,sessionId=scope.session_id,intent='refund_after_sale',intentSchemaVersion='2.0',contextProtocolVersion='2.1',
        phase=phase,status='waiting_confirmation' if phase=='confirmation' else 'waiting_input',slots={'voucherId':'fixture-voucher-1'},choices=tools.vouchers,query='我要退款')
    if phase=='confirmation':
        original['slots']['reason']='不想要了';original['prepared']={'confirmationGrantId':'synthetic-private','confirmationExpiresAt':'2030-01-01T00:00:00Z'}
        original['summary']={'action':'request_refund','resourceId':'fixture-voucher-1','title':'确认退款'}
    runs.save(original)
    engine=RunEngine(Classifier(intent),Extractor(),tools,runs,conversation_store=store,context_resolver=resolve)
    return engine,scope,store,runs,tools


def execute(engine,scope,query,turn,**context):
    """每轮沿用原 run 和新可信来源，捕获真实状态机输出，不绕过授权检查。"""
    import asyncio
    from service.models import RunRequest
    request=RunRequest(schemaVersion='2.1',userId=scope.user_id,sessionId=scope.session_id,runId='original-run',traceId=f'trace-{turn}',query=query,
        context={'mode':'confirm','confirmationAccepted':False,'conversationSource':{'sourceMessageId':f'source-{turn}','conversationEpoch':scope.epoch,'turnSequence':turn,'historyRecorded':True},**context})
    events=[]
    async def emit(kind,payload,status='running'):
        """只收集引擎实际输出，字段合法性另由协议回归覆盖。"""
        events.append({'type':kind,'payload':payload,'status':status})
    asyncio.run(engine.execute(request,emit));return events


def test_real_engine_clarification_answer_does_not_become_refund_reason(api,repository):
    """三轮实际引擎：歧义→选第二张→填写原因，选项答案不能提前准备退款。"""
    engine,scope,store,runs,tools=engine_case(repository)
    first=execute(engine,scope,'这张券',2)
    assert first[-1]['payload']['inputKey']=='context_reference' and runs.load('original-run')['phase']=='reason'
    execute(engine,scope,'第二个',3)
    after=runs.load('original-run')
    assert after['phase']=='reason' and 'reason' not in after['slots'] and not after.get('contextClarification') and tools.calls==[]
    execute(engine,scope,'不想要了',4)
    assert [row[0] for row in tools.calls]==['prepare_refund']
    assert runs.load('original-run')['slots']['reason']=='不想要了'


def test_changed_target_does_not_consume_old_confirmation(api,repository):
    """可信确认仍只适用于旧券，当前明确选第二张时必须重新准备，不能提交第一张。"""
    from conversation.models import ConversationEvent
    engine,scope,store,runs,tools=engine_case(repository,phase='confirmation')
    evidence={'presentationId':'refund-list','version':1,'resourceType':'voucher','orderedIds':['fixture-voucher-1','fixture-voucher-2'],'sourceMessageId':'source-1'}
    store.append_events(scope,(ConversationEvent(source_id='source-1',turn_seq=1,event_seq=3,run_id='original-run',trace_id='t',kind='presentation',body={'evidence':evidence}),),1)
    execute(engine,scope,'就这个',2,selectionRef={'presentationId':'refund-list','version':1,'ordinal':2},confirmationAccepted=True)
    assert [row[0] for row in tools.calls]==['prepare_refund']
    after=runs.load('original-run');assert after['slots']['voucherId']=='fixture-voucher-2' and after['actionVersion']==2
    assert after['contextInvalidatedActions'][0]['prepared']['confirmationGrantId']=='synthetic-private'


def test_valid_confirmation_still_follows_original_path(api,repository):
    """没有对象修订的可信确认提交一次，消歧门控不得吞掉已有合法确认。"""
    engine,scope,store,runs,tools=engine_case(repository,phase='confirmation')
    execute(engine,scope,'确认',2,confirmationAccepted=True)
    assert [row[0] for row in tools.calls]==['request_refund']
    assert runs.load('original-run')['status']=='succeeded'


@pytest.mark.parametrize('uncertain',[False,True])
def test_opt_in_greeting_preserves_b2_and_uncertain_write_priority(api,repository,uncertain):
    """启用解析后，纯问候仍取消待填原因；写入不明必须优先核查，不能假称已取消。"""
    engine,scope,store,runs,tools=engine_case(repository,intent='greeting')
    if uncertain:
        original=runs.load('original-run');original['inFlightWrite']='request_refund';runs.save(original)
    output=execute(engine,scope,'你好',2)
    assert tools.calls==[] and 'reason' not in runs.load('original-run')['slots']
    if uncertain:
        assert output[-1]['type']=='error' and runs.load('original-run')['inFlightWrite']=='request_refund'
    else:
        assert output[-1]['status']=='cancelled' and not runs.load('original-run').get('contextClarification')


def test_concurrent_context_change_after_answer_snapshot_requires_refresh(api,repository):
    """答案追加期间另一来源改动了上下文时，旧候选版本不能绕过二次核对继续原操作。"""
    from conversation.models import ConversationEvent
    engine,scope,store,runs,tools=engine_case(repository)
    execute(engine,scope,'这张券',2)
    append=store.append_events
    def concurrent(scope_arg,rows,version):
        """只在本轮用户事件入库后注入另一真实来源，模拟不同 run 的并行更新。"""
        result=append(scope_arg,rows,version)
        if any(row.kind=='user' and row.source_id=='source-3' for row in rows) and result.status=='accepted':
            event=ConversationEvent(source_id='other-source',turn_seq=4,event_seq=0,run_id='another-run',trace_id='other-trace',kind='user',body={'text':'另一任务更新'})
            append(scope_arg,(event,),result.version)
        return result
    store.append_events=concurrent
    execute(engine,scope,'第二个',3)
    after=runs.load('original-run')
    assert after.get('contextClarification') and after['slots']['voucherId']=='fixture-voucher-1' and tools.calls==[]


def test_negated_known_object_is_not_offered_as_positive_clarification(api,repository):
    """不是这张券只排除当前对象，后续澄清列表不得再次把同一张列为正向选项。"""
    engine,scope,store,runs,tools=engine_case(repository)
    execute(engine,scope,'不是 fixture-voucher-1',2)
    choices=runs.load('original-run')['contextClarification']['candidates']
    assert all(row['resource_id']!='fixture-voucher-1' for row in choices) and tools.calls==[]


def test_new_task_during_reason_wait_keeps_original_phase(api,repository):
    """既有 B2 分类识别到另一业务任务时只问处理方式，不把营业时间问题填为原因。"""
    engine,scope,store,runs,tools=engine_case(repository,intent='store_info')
    execute(engine,scope,'查下另一家营业时间',2)
    after=runs.load('original-run')
    assert after['phase']=='reason' and after['contextClarification']['kind']=='task_switch' and tools.calls==[] and 'reason' not in after['slots']
    execute(engine,scope,'继续当前任务',3)
    after=runs.load('original-run');assert after['phase']=='reason' and 'reason' not in after['slots'] and not after.get('contextClarification')


def test_coupon_choice_cannot_resume_refund_of_old_voucher(api,repository):
    """用户消歧选了优惠券时不能继续旧团购券退款，须保留独立等待并说明对象类别。"""
    from conversation.models import ConversationEvent
    engine,scope,store,runs,tools=engine_case(repository)
    coupon=entity('coupon','coupon-a')
    store.append_events(scope,(ConversationEvent(source_id='source-1',turn_seq=1,event_seq=3,run_id='original-run',trace_id='t',kind='tool_result',
        body={'validated':True,'tool_name':'query_coupon','objects':[coupon],'data':{}}),),1)
    execute(engine,scope,'把它退了',2)
    execute(engine,scope,'第三个',3)
    after=runs.load('original-run')
    assert after.get('contextClarification') and 'couponId' not in after['slots'] and 'reason' not in after['slots'] and tools.calls==[]
