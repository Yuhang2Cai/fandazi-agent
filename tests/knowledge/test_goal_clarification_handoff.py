"""初始复合目标追问的交接：用户回答交给逐目标规划，不能误作购买对象选择。

使用真实会话存储与状态机；模型及工具为显式组件替身，在线复验另留证据。
"""
import pytest
from dag.models import DAGGoal,DAGPlan,DAGTask
from tests.test_context_execution import engine_case,run
from tests.test_context_interpretation import output
from tests.task_test_support import task_case


@pytest.fixture
def repository(task_case):
    """复用已核身份的19336私有MySQL连接，新scope隔离；不运行会清理全库的历史保留期测试。"""
    import uuid
    import conversation.models as models
    scope=models.ConversationScope(user_id='synthetic-goal-answer',session_id=str(uuid.uuid4()),epoch='epoch-a')
    return task_case['ledger'],scope,models


@pytest.mark.parametrize('source_fault',[None,'missing','foreign'])
def test_initial_goal_answer_reaches_planner_without_global_object_disambiguation(repository,source_fault):
    """整句中的“这个目标”是对未建图目标的说明；仍由计划逐目标原文/对象核验，不创建业务引用。"""
    case=engine_case(repository,'composite',output())
    engine,_,_,runs,tools,_=case
    original_invoke=tools.invoke
    async def invoke(name,payload,request,task_id,action_version=1):
        """仅补本例明确的知识回执，其他工具沿原严格替身拒绝；不把组件来源冒称审核语料。"""
        if name=='query_faq':
            tools.calls.append((name,payload,request.run_id,task_id))
            return {'faqs':[{'id':'synthetic-faq','question':'退款条件','answer':'合成规则：须符合服务端退款校验。'}]}
        return await original_invoke(name,payload,request,task_id,action_version)
    tools.invoke=invoke
    original='请说明团购券的退款申请条件，同时为我购买一张去上海的机票。'
    answer='不订机票了，取消订机票这个目标；只说明团购券的退款申请条件。'
    class Planner:
        """第一轮要求用户处理不支持目标，第二轮只返回原文已有的知识节点。"""
        calls=[]
        async def plan(self,request,retry_feedback=()):
            """捕获实际规划输入，确保原句与本轮补充并存，不把取消理解成工具授权。"""
            self.calls.append(request.query)
            if len(self.calls)==1:
                return DAGPlan('unresolved','synthetic','component',(),
                    (DAGGoal('unsupported','购买机票','购买一张去上海的机票','unsupported','group_buy_order','purchase'),))
            return DAGPlan('knowledge','synthetic','component',
                (DAGTask('faq','faq','query_faq',{'question':'团购券的退款申请条件'},goal_ids=('knowledge',)),),
                (DAGGoal('knowledge','退款条件','说明团购券的退款申请条件','planned','faq','explain'),))
    planner=Planner();engine.planner=planner
    first=run(case,original)
    assert first[-1]['kind']=='input_required' and runs.load('run-current')['phase']=='goal_clarification'
    assert not tools.calls
    if source_fault:
        # 明确模拟旧检查点缺锚点或持久锚点损坏；不能猜历史原句、借补充轮或跨任务来源继续执行。
        saved=runs.load('run-current')
        if source_fault=='missing':saved.pop('goalQuerySourceMessageId',None)
        else:saved['goalQuerySourceMessageId']='foreign-source'
        runs.save(saved)
    # 一旦已经是明确的目标追问，不能再让通用对象模型要求用户选择一个不存在的对象。
    async def wrong_layer(*args,**kwargs):
        """若错误进入对象解析，产生指定断言；不伪造模型网络或在线成绩。"""
        pytest.fail('目标追问答案错误进入通用对象解析层')
    engine.context_model_resolver=wrong_layer
    second=run(case,answer,turn=2)
    if source_fault:
        assert second[-1]['kind']=='error' and second[-1]['payload']['code']=='VALIDATION_ERROR'
        assert not tools.calls
        return
    assert len(planner.calls)==2 and original in planner.calls[1] and answer in planner.calls[1]
    assert second[-1]['kind']=='run_completed'
    assert [row[0] for row in tools.calls]==['query_faq']
    # 后续确认/恢复要重验原计划，目标原文仍来自第一轮；不能将取消说明的来源ID与第一轮正文错配。
    state=runs.load('run-current')
    assert state['planSourceMessageId']=='source-1','初始追问后计划来源被错误改为补充轮'
    from conversation.session import ContextSession
    from service.dag_runtime import context_plan_evidence,_restore_plan
    session=ContextSession(case[2].load_snapshot(case[1]),'run-current',engine.context_settings,
        current_source_id='future-confirmation',task_run_ids=frozenset({'run-current'}))
    evidence=context_plan_evidence(_restore_plan(state['plan']),session,engine.intent_policy,original,
        origin_source_id=state['planSourceMessageId'])
    assert evidence['errors']==[], '已完成的规划必须仍能沿原用户来源通过后续恢复核验'


@pytest.mark.parametrize('field,value',[('plan',{'tasks':[]}),('taskActions',{'write':{}}),
    ('uncertain',True),('inFlightWrite','write'),('prepared',{'grant':'synthetic'}),
    ('contextClarification',{'kind':'reference'}),('phase','confirmation'),('intent','group_buy_order')])
def test_existing_objects_or_writes_keep_original_reference_gate(field,value):
    """已经形成图、对象澄清、准备或未知写的任务不得借目标追问分流跳过原安全检查。"""
    from service.engine import RunEngine
    state=dict(intent='composite',phase='goal_clarification',status='waiting_input',awaitingQuestion='请说明目标')
    state[field]=value
    assert hasattr(RunEngine,'_awaiting_goal_definition'),'缺少初始目标追问分流'
    assert not RunEngine._awaiting_goal_definition(state)


def test_ownership_prompt_keeps_partial_goal_cancellation_in_original_task():
    """真实r4把取消一个子目标误建新FAQ任务；送入模型的规则必须区分部分目标修订与整任务取消。"""
    import asyncio,copy,json
    from service.task_inputs import OwnershipModel
    from tests.test_context_session import settings
    from tests.test_task_input_ownership import directory,decision
    config=settings(window_tokens=64000,output_tokens=3000)
    config['budget']['profiles']['task_ownership']=copy.deepcopy(config['budget']['profiles']['slot_extract'])
    requests=[]
    async def invoke(wire):
        """仅截取实际预算后的请求，不声称合成候选证明真实语义模型正确。"""
        requests.append(wire);return json.dumps(decision('合成修订','revise','task-0',3))
    asyncio.run(OwnershipModel(config,invoke)('合成修订',directory()))
    prompt=requests[0]['messages'][0]['content']
    assert '取消其中一个目标而保留其余目标属于revise' in prompt
    assert '不能把保留的知识问题另建insert任务' in prompt
