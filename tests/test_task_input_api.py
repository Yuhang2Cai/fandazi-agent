"""TL-06受理前API：真实ASGI/JWT/MySQL，分类/解释模型明确替身，不伪称在线模型。"""
import asyncio
import copy
from types import SimpleNamespace
import httpx
import pytest
from tests.task_test_support import task_case
from tests.test_task_input_ownership import directory,decision
from tests.test_context_session import settings
from service.task_inputs import (
    OwnershipModel,
    TaskInputCoordinator,
    TaskInputRequest,
    _has_explicit_background_control,
)
from service.app import create_app
import jwt
import time


def coordinator(c,*,invalid=False):
    """工具故意不提供；归属与分类阶段若尝试工具就属于实现错误。"""
    counts={'classify':0,'interpret':0,'semantic':0}
    c['before_input']=c['runs'].load(c['request'].run_id)
    def classify(query,trace,**kwargs):
        # 既有审计列CHAR(36)只接受UUID；临时run字符串不能直接作为审计trace写入。
        import uuid
        assert str(uuid.UUID(trace))==trace and len(trace)==36
        counts['classify']+=1;return SimpleNamespace(intent='store_info')
    async def extract(*args):
        counts['interpret']+=1;return {'status':'invalid'} if invalid else {'status':'ready','purpose':'query'}
    async def semantic(query,tasks):
        counts['semantic']+=1;return decision(query)
    engine=SimpleNamespace(classifier=SimpleNamespace(decide=classify),extractor=SimpleNamespace(interpret=extract),
        context_settings=settings(),context_resolver=None)
    engine.task_inputs=TaskInputCoordinator(engine,c['store'],semantic)
    return engine,counts


def payload(c):
    """合法原文和公开目录由合成Spring内部调用构造，不含原退款原因/准备凭证。"""
    return dict(schemaVersion='2.2',scope={'userId':c['scope'].user_id,'sessionId':c['scope'].session_id,'conversationEpoch':c['scope'].epoch},
        requestId='input-api',query='先查一下门店营业时间',directory=directory())


def test_internal_input_route_exists_before_any_business_admission(task_case):
    """先建立404指定断言红测；实际入口只返回解释，不受理/暂停原退款或调用业务工具。"""
    c=task_case;engine,counts=coordinator(c);secret='synthetic-task-input-api-secret-32-characters'
    app=create_app(engine,secret)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://synthetic',trust_env=False) as client:
            token=jwt.encode({'sub':c['scope'].user_id,'exp':int(time.time())+60},secret,algorithm='HS256')
            return await client.post('/internal/v2/agent/task-inputs/interpret',json=payload(c),headers={'Authorization':'Bearer '+token})
    response=asyncio.run(run())
    assert response.status_code==200,'受理前输入解释入口尚未接线'
    assert response.json()['action']=='insert' and response.json()['intent']=='store_info'
    assert counts=={'classify':1,'interpret':1,'semantic':1}
    assert c['runs'].load(c['request'].run_id)==c['before_input']


def test_retry_reuses_persisted_interpretation_even_after_directory_changes(task_case):
    """重试回同解释，目录新版本不能迫使模型重跑并反向改任务；Spring后续CAS仍必须核旧版本。"""
    c=task_case;engine,counts=coordinator(c);raw=payload(c)
    first=asyncio.run(engine.task_inputs.interpret(TaskInputRequest.model_validate(raw)))
    raw['directory']['focusVersion']+=1
    again=asyncio.run(engine.task_inputs.interpret(TaskInputRequest.model_validate(raw)))
    assert first==again and counts=={'classify':1,'interpret':1,'semantic':1}
    assert c['runs'].load(c['request'].run_id)==c['before_input']


def test_invalid_new_goal_does_not_stop_or_fill_original_task(task_case):
    """新目标分类后目的不合法只澄清；原因/slots/原停点和业务trace完全不变。"""
    c=task_case;engine,counts=coordinator(c,invalid=True)
    result=asyncio.run(engine.task_inputs.interpret(TaskInputRequest.model_validate(payload(c))))
    assert result['action']=='clarify' and result['taskKind'] is None
    assert c['runs'].load(c['request'].run_id)==c['before_input'] and counts['interpret']==1


def test_ownership_model_serializes_only_public_directory_and_exact_raw_input():
    """核对真正传给适配器的完整JSON请求和预算；其他任务私有退款正文不在请求材料中。"""
    config=settings(window_tokens=64000,output_tokens=3000)
    config['budget']['profiles']['task_ownership']=copy.deepcopy(config['budget']['profiles']['slot_extract'])
    requests=[]
    async def invoke(wire):
        import json
        requests.append(wire);return json.dumps(decision('先查营业时间'),ensure_ascii=False)
    model=OwnershipModel(config,invoke)
    result=asyncio.run(model('先查营业时间',directory()))
    wire=requests[0]
    assert result['candidates'][0]['controlAction']=='insert'
    assert wire['model']=='synthetic-test' and wire['max_tokens']==3000 and wire['response_format']=={'type':'json_object'}
    assert '先查营业时间' in str(wire) and all(key not in str(wire) for key in ['confirmationGrantId','prepared','退款原因私密行程'])


def test_empty_directory_fewshot_has_valid_targets_and_exact_span():
    """模型空目录示例必须通过正式语义校验：新目标无ID，第二候选也不得引用不存在的任务。"""
    import json
    from conversation.task_interpreter import TaskInterpreter
    config=settings(window_tokens=64000,output_tokens=3000)
    config['budget']['profiles']['task_ownership']=copy.deepcopy(config['budget']['profiles']['slot_extract'])
    requests=[]
    async def invoke(wire):
        requests.append(wire);return json.dumps(decision('先查营业时间'),ensure_ascii=False)
    empty=dict(schemaVersion='2.2',focusVersion=0,throughTaskEventId=0,currentTask=None,pausedTasks=[])
    asyncio.run(OwnershipModel(config,invoke)('先查营业时间',empty))
    messages=requests[0]['messages']
    assert len(messages)>=4,'空目录缺少经过真实契约校验的归属示例'
    example=json.loads(messages[1]['content']);answer=json.loads(messages[2]['content'])
    result=TaskInterpreter().validate_semantic(example['query'],example['directory'],answer)
    assert result.action=='insert' and result.new_request==example['query']
    assert result.target_task_id is None and result.target_task_version is None
    assert json.loads(messages[-1]['content'])['query']=='先查营业时间'


def test_active_task_fewshots_obey_action_specific_span_contract():
    """真实购买拒绝回归：活跃选择后的跟进/新购买示例须合法，continue不能附新请求切片。"""
    import json
    from conversation.task_interpreter import TaskInterpreter
    config=settings(window_tokens=64000,output_tokens=3000)
    config['budget']['profiles']['task_ownership']=copy.deepcopy(config['budget']['profiles']['slot_extract'])
    requests=[]
    async def invoke(wire):
        requests.append(wire);return json.dumps(decision('先查营业时间'),ensure_ascii=False)
    asyncio.run(OwnershipModel(config,invoke)('先查营业时间',directory()))
    messages=requests[0]['messages'];found={}
    for index,message in enumerate(messages[:-1]):
        if message['role']!='assistant':continue
        example=json.loads(messages[index-1]['content']);answer=json.loads(message['content'])
        if example['directory']['currentTask'] is None:continue
        result=TaskInterpreter().validate_semantic(example['query'],example['directory'],answer)
        assert result.action!='clarify','活跃任务提示示例违反正式归属契约'
        found[result.action]=answer
    assert {'continue','insert'}<=set(found),'缺少活跃选择跟进与新购买的合法示例'
    assert found['continue']['newRequestSpan'] is None


def test_no_task_input_still_records_the_real_thirteen_class_intent():
    """归属层先判为无任务时仍须运行十三类分类，避免带前导语的问候被观测成越界。"""
    class Store:
        """只保存本次归属回执；本测试不创建业务任务或读取历史运行。"""
        saved=None
        def input_decision(self,*args):return self.saved
        def save_input_decision(self,scope,request_id,fingerprint,result):self.saved=copy.deepcopy(result);return self.saved
    store=Store();counts={'classify':0,'interpret':0,'semantic':0}
    query='继续刚才的话题，你好，请介绍一下你自己。'
    def classify(text,trace,**kwargs):
        """返回已冻结的问候类；此分类不创建业务任务或调用工具。"""
        counts['classify']+=1;return SimpleNamespace(intent='greeting')
    async def extract(*args):
        """问候目的应由固定映射产生，不需要类内抽取。"""
        counts['interpret']+=1;raise AssertionError('问候不得调用类内解释器')
    async def semantic(text,tasks):
        """复现真实归属模型把带前导语问候判为 no_task 的结果。"""
        counts['semantic']+=1;return decision(text,action='no_task')
    engine=SimpleNamespace(classifier=SimpleNamespace(decide=classify),extractor=SimpleNamespace(interpret=extract),
        context_settings=settings(),context_resolver=None)
    coordinator=TaskInputCoordinator(engine,store,semantic)
    raw=dict(schemaVersion='2.2',scope={'userId':'synthetic-user','sessionId':'synthetic-session','conversationEpoch':'synthetic-epoch'},
        requestId='input-no-task-greeting',query=query,directory=directory())

    result=asyncio.run(coordinator.interpret(TaskInputRequest.model_validate(raw)))

    assert result['action']=='no_task' and result['intent']=='greeting' and result['purpose']=='chat'
    assert counts=={'classify':1,'interpret':0,'semantic':1}


def test_resume_without_control_evidence_is_reclassified_as_a_new_request():
    """后台任务不能仅因业务原文相关而被恢复；没有继续语义时应把整句交十三类新请求链路。"""
    class Store:
        """保存一次合成回执；新请求路径不读取旧任务私有正文。"""
        saved=None
        def input_decision(self,*args):return self.saved
        def save_input_decision(self,scope,request_id,fingerprint,result):self.saved=copy.deepcopy(result);return self.saved
    store=Store();query='查询我的团购投诉结果。';counts={'classify':0,'interpret':0,'semantic':0}
    paused=directory(paused=1,current=False)
    # 目标任务模拟一个已暂停购买，确保新投诉查询不能沿旧交易恢复。
    paused['pausedTasks'][0].update(intent='group_buy_order',taskKind='transaction',title='购买合成套餐')
    async def semantic(text,tasks):
        """复现模型把明确新查询错误指向唯一暂停任务。"""
        counts['semantic']+=1;return decision(text,action='resume',target='task-1',version=3)
    def classify(text,trace,**kwargs):
        """原十三类分类确认这是投诉查询。"""
        counts['classify']+=1;return SimpleNamespace(intent='complaint')
    async def extract(*args):
        """投诉结果只读目的经类内解释后形成新任务。"""
        counts['interpret']+=1;return {'status':'ready','purpose':'query'}
    engine=SimpleNamespace(classifier=SimpleNamespace(decide=classify),extractor=SimpleNamespace(interpret=extract),
        context_settings=settings(),context_resolver=None)
    coordinator=TaskInputCoordinator(engine,store,semantic)
    raw=dict(schemaVersion='2.2',scope={'userId':'synthetic-user','sessionId':'synthetic-session','conversationEpoch':'synthetic-epoch'},
        requestId='input-no-implicit-resume',query=query,directory=paused)

    result=asyncio.run(coordinator.interpret(TaskInputRequest.model_validate(raw)))

    assert result['action']=='insert' and result['intent']=='complaint' and result['purpose']=='query'
    assert result['newRequest']==query and result['targetTaskId'] is None
    assert counts=={'classify':1,'interpret':1,'semantic':1}


@pytest.mark.parametrize(
    "query",
    (
        "接续暂停列表中的办理",
        "把暂停工作接回当前办理",
        "将保留的事项重新接上",
        "重新打开暂存区里的流程",
    ),
)
def test_reviewed_background_control_verbs_preserve_ambiguous_clarification(query):
    """受审核的恢复同义表达必须保留任务归属澄清，不能降成十三类新请求。

    场景来自多个暂停任务下的真实回归：归属层已经判定目标不唯一时，协调器只应检查
    原文是否明确表达后台控制，不能因为动词词表缺项而绕过安全澄清。
    """
    assert _has_explicit_background_control(query, "resume") is True


@pytest.mark.parametrize(
    "query",
    (
        "连接商家的无线网络",
        "打开团购订单详情",
        "查询我的投诉处理结果",
    ),
)
def test_business_queries_do_not_gain_background_control_evidence(query):
    """普通连接、打开和查询表达不构成恢复授权，避免扩大后台任务控制权限。"""
    assert _has_explicit_background_control(query, "resume") is False


def test_explicit_resume_wording_keeps_ownership_clarification_without_classifying_new_goal():
    """归属模型已判多暂停任务歧义时，明确恢复原文不得再进入十三类分类。"""
    class Store:
        """只保存一次合成归属回执；该路径不读取任务正文或创建业务 run。"""
        saved=None
        def input_decision(self,*args):return self.saved
        def save_input_decision(self,scope,request_id,fingerprint,result):self.saved=copy.deepcopy(result);return self.saved

    async def semantic(text,tasks):
        """模拟模型高分选择第一项；解释器应按多候选来源门禁把它收窄为澄清。"""
        return decision(text,action='resume',target='task-1',version=3)

    def classify(*args,**kwargs):
        """目标歧义已在归属层闭合，调用十三类分类表示协调器错误降级。"""
        raise AssertionError('明确后台恢复歧义不得按新业务重新分类')

    engine=SimpleNamespace(
        classifier=SimpleNamespace(decide=classify),
        extractor=SimpleNamespace(interpret=None),
        context_settings=settings(),
        context_resolver=None,
    )
    paused=directory(paused=2,current=False)
    raw=dict(
        schemaVersion='2.2',
        scope={'userId':'synthetic-user','sessionId':'synthetic-session','conversationEpoch':'synthetic-epoch'},
        requestId='input-explicit-ambiguous-resume',
        query='接续暂停列表中的办理',
        directory=paused,
    )

    result=asyncio.run(TaskInputCoordinator(engine,Store(),semantic).interpret(TaskInputRequest.model_validate(raw)))

    assert result['action']=='clarify' and result['targetTaskId'] is None
    assert result['reasonCode'] in {'ambiguous_paused_reference','ambiguous_paused_task_reference','ambiguous_resume_target'}


def test_clarification_without_control_evidence_does_not_bind_a_paused_task():
    """没有前台任务时，明确 FAQ 不应仅因正文提到订单就被暂停目录吞成任务引用歧义。"""
    class Store:
        """保存一次合成回执，不提供旧任务正文。"""
        saved=None
        def input_decision(self,*args):return self.saved
        def save_input_decision(self,scope,request_id,fingerprint,result):self.saved=copy.deepcopy(result);return self.saved
    query='解释团购订单开票规则。';paused=directory(paused=1,current=False);counts={'classify':0,'interpret':0,'semantic':0}
    paused['pausedTasks'][0].update(intent='group_buy_order',taskKind='transaction',title='购买合成套餐')
    async def semantic(text,tasks):
        """复现归属模型受暂停购买标题干扰而返回澄清。"""
        counts['semantic']+=1;return decision(text,action='clarify')
    def classify(text,trace,**kwargs):
        """原十三类分类确认完整原文属于 FAQ。"""
        counts['classify']+=1;return SimpleNamespace(intent='faq')
    async def extract(*args):
        """沿当前受理契约返回 FAQ 的 explain 目的。"""
        counts['interpret']+=1;return {'status':'ready','purpose':'explain'}
    engine=SimpleNamespace(classifier=SimpleNamespace(decide=classify),extractor=SimpleNamespace(interpret=extract),
        context_settings=settings(),context_resolver=None)
    coordinator=TaskInputCoordinator(engine,Store(),semantic)
    raw=dict(schemaVersion='2.2',scope={'userId':'synthetic-user','sessionId':'synthetic-session','conversationEpoch':'synthetic-epoch'},
        requestId='input-paused-faq',query=query,directory=paused)

    result=asyncio.run(coordinator.interpret(TaskInputRequest.model_validate(raw)))

    assert result['action']=='insert' and result['intent']=='faq' and result['purpose']=='explain'
    assert result['newRequest']==query and counts=={'classify':1,'interpret':1,'semantic':1}
