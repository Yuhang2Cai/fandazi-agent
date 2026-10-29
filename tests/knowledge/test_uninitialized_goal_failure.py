"""目标规划前拒绝必须正常持久关闭轮次；不能借缺目标事件绕过已初始化目标或未知写检查。"""
import asyncio
import copy
import hashlib
import uuid
from types import SimpleNamespace
import pytest
from conversation.task_control import TaskRuntime
from conversation.tasks import TaskConflict
from service.engine import RunEngine
from service.models import RunRequest, ToolFailure
from tests.task_test_support import task_case


@pytest.mark.parametrize('outcome',['failed','parse_failed','needs_clarification','unsupported'])
def test_planning_failure_completes_without_fabricating_goals_and_replays(task_case,outcome):
    """真实MySQL持久化、真实协调器和引擎；模型边界指定规划拒绝，不能虚构目标结果填Schema。"""
    raw=task_case['request'].model_dump(by_alias=True);suffix=uuid.uuid4().hex
    raw.update(schemaVersion='2.3',runId='reject-run-'+suffix,traceId='reject-trace-'+suffix,query='知识与购买复合请求')
    admission=raw['context']['taskAdmission'];fence=admission['fence']
    fence.update(conversationTaskId='reject-task-'+suffix,runId=raw['runId'],turnId='reject-turn-'+suffix)
    admission['protocolVersion']='2.3';source=raw['context']['conversationSource'];source['sourceMessageId']='reject-source-'+suffix
    admission['sourceMessageId']=source['sourceMessageId']
    raw['context']['goalContext']=dict(goalRevision=1,planRevision=1,effectVersion=0,goalIds=['bootstrap-'+fence['conversationTaskId']])
    request=RunRequest.model_validate(raw)

    class Authority:
        """组件Spring边界替身只记录补交；真实双服务结果另计，不能当此测试在线运行。"""
        completion=None
        async def admission(self,request):
            """返回同请求来源和许可，不允许另一轮次或另一正文混入。"""
            return dict(traceId=request.trace_id,bodySha256=hashlib.sha256(request.query.encode()).hexdigest(),
                source=source,admission=admission,completedResult=self.completion)
        async def complete(self,request,completion):
            """首次与重放必须同一结果，禁止用重新规划结果覆盖原失败。"""
            if self.completion is not None:assert self.completion==completion
            self.completion=copy.deepcopy(completion)

    class Planner:
        """指定边界异常用于重现原合法错误被目标完成校验掩盖；不调用在线模型。"""
        calls=0
        async def plan(self,*args,**kwargs):
            """返回既有ToolFailure，要求保留原code/message且不调用任何工具。"""
            self.calls+=1
            if outcome=='failed':raise ToolFailure('VALIDATION_ERROR','合成指定规划拒绝')
            if outcome=='parse_failed':
                # 真实Planner结构错误是ValueError子类，必须转换成有限失败完成，不能让认领永远占用。
                from dag.planner import DAGPlannerError
                raise DAGPlannerError('planner_invalid_output','合成单目标解析失败')
            # 目标仍待澄清/不支持时返回经过结构约束的空图，真实工作流必须先问用户而非初始化假合同。
            from dag.models import DAGPlan,DAGGoal
            return DAGPlan('synthetic-unresolved','synthetic-model','test-v1',(),
                (DAGGoal('pending','合成知识与购买','知识与购买复合请求',outcome,intent='group_buy_order',purpose='purchase'),))
    class Classifier:
        """固定composite，只测目标初始化前状态转移。"""
        def decide(self,*args,**kwargs):return SimpleNamespace(intent='composite')
    authority=Authority();planner=Planner();store=task_case['store']
    engine=RunEngine(Classifier(),None,None,task_case['runs'],planner,task_runtime=TaskRuntime(store,authority,enabled=True))
    output=[]
    async def emit(kind,payload,status='running',**kwargs):
        """保存公开事件，核对没有伪造goal_outcomes或工具事件。"""
        output.append((kind,payload,status))
    asyncio.run(engine.execute(request,emit))
    failed=outcome in {'failed','parse_failed'}
    assert output[0][0]=='run_started' and output[-1][0]==('error' if failed else 'input_required')
    assert not any(row[0] in {'goal_outcomes','tool_result','confirmation_required','run_completed'} for row in output)
    if outcome=='failed':assert output[-1][1]['message']=='合成指定规划拒绝'
    elif outcome=='parse_failed':assert output[-1][1]['code']=='VALIDATION_ERROR' and '合成单目标' not in output[-1][1]['message']
    else:assert output[-1][1]['inputKey']=='query' and not output[-1][1]['candidates']
    assert authority.completion['result']['status']==('failed' if failed else 'waiting_input')
    assert store.goal_state(fence)['goalContracts']==[]
    first=copy.deepcopy(output);output.clear()
    asyncio.run(engine.execute(RunRequest.model_validate(raw),emit))
    assert planner.calls==1 and output==first


@pytest.mark.parametrize('fault',['initialized','pending_revision','effect','plan','actions','completed','uncertain','input_stop','tool_event','missing_error'])
def test_missing_goal_result_exception_is_limited_to_empty_initial_failure(fault):
    """任何已规划、已执行、未知写或非失败停点都仍需完整目标结果，不能通过新增例外绕过。"""
    import conversation.goal_completion as module
    state=dict(status='failed',phase='initial')
    goal=dict(goalRevision=1,planRevision=1,effectVersion=0,goalContracts=[],evidenceRefs=[],goalOutcomes=[],
        planRevisions=[],activeRequestId=None,pendingRequestId=None)
    error={'code':'VALIDATION_ERROR','message':'合成规划拒绝','retryable':False}
    result=dict(schemaVersion='2.3',status='failed',events=[dict(eventType='run_started',payload={},status='running'),
        dict(eventType='error',payload=error,status='failed')],error=error)
    if fault=='initialized':goal['goalContracts']=[{'goalId':'already-active'}]
    elif fault=='pending_revision':goal['pendingRequestId']='uncertain-revision'
    elif fault=='effect':goal['effectVersion']=1
    elif fault=='plan':state['plan']={'plan_id':'existing'}
    elif fault=='actions':state['taskActions']={'node':{'outcome':'committed'}}
    elif fault=='completed':state['completedTasks']={'node':{'orderId':'original'}}
    elif fault=='uncertain':state['uncertain']=True
    elif fault=='input_stop':result['status']='waiting_input'
    elif fault=='tool_event':result['events'].insert(1,dict(eventType='tool_result',payload={},status='running'))
    elif fault=='missing_error':result.pop('error')
    assert not module.is_uninitialized_stop(state,result,goal)


def test_store_rechecks_persisted_actions_before_accepting_empty_completion(task_case):
    """绕过协调器直接补交也必须被MySQL事务拒绝；已有写检查点不可被缺失目标更新覆盖。"""
    from service.streaming import make_event
    case=task_case;request=case['request'].model_copy(update={'schema_version':'2.3'})
    request.context['goalContext']=dict(goalRevision=1,planRevision=1,effectVersion=0,
        goalIds=['bootstrap-'+case['fence']['conversationTaskId']])
    state=copy.deepcopy(case['state']);state['status']='failed'
    case['store'].save_checkpoint(case['fence'],case['owner'],state)
    error=dict(code='VALIDATION_ERROR',message='不能隐藏原写',retryable=False)
    events=[make_event(request,case['store'].contracts,0,'run_started',{},'running'),
        make_event(request,case['store'].contracts,1,'error',error,'failed')]
    completion=dict(schemaVersion='2.3',turnId=case['fence']['turnId'],fence=case['fence'],
        sourceMessageId=request.context['conversationSource']['sourceMessageId'],result=dict(schemaVersion='2.3',runId=request.run_id,
            traceId=request.trace_id,status='failed',intent='composite',events=events,error=error))
    with pytest.raises(TaskConflict,match='非空初始化停点'):
        case['store'].complete(case['fence'],case['owner'],completion)
    assert case['runs'].load(request.run_id)['completedTasks']==state['completedTasks']


@pytest.mark.parametrize('fault',[None,'business_field','different_question','candidates','initialized','actions'])
def test_initial_clarification_requires_exact_empty_persisted_stop(fault):
    """合法初始目标追问可完成；问题不符、业务候选、已初始化目标或动作不能通过空图例外。"""
    from conversation.goal_completion import is_uninitialized_stop
    state=dict(status='waiting_input',phase='goal_clarification',awaitingQuestion='请说明目标')
    goal=dict(goalRevision=1,planRevision=1,effectVersion=0,goalContracts=[],evidenceRefs=[],goalOutcomes=[],
        planRevisions=[],activeRequestId=None,pendingRequestId=None)
    payload=dict(question='请说明目标',inputKey='query',candidates=[])
    if fault=='business_field':payload['inputKey']='reason'
    elif fault=='different_question':payload['question']='另一条问题'
    elif fault=='candidates':payload['candidates']=[{'id':'cannot-supply'}]
    elif fault=='initialized':goal['goalContracts']=[{'goalId':'existing'}]
    elif fault=='actions':state['taskActions']={'node':{'outcome':'reserved'}}
    result=dict(schemaVersion='2.3',status='waiting_input',events=[dict(eventType='run_started',status='running',payload={}),
        dict(eventType='input_required',status='waiting_input',payload=payload)])
    assert is_uninitialized_stop(state,result,goal)==(fault is None)
