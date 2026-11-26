"""CC-09 复合目标接入：规划预算、逐目标目的与对象来源，禁止全局页面覆盖。"""
import asyncio
import inspect
import json
from dataclasses import asdict
from types import SimpleNamespace
import pytest
from dag.models import DAGGoal,DAGTask,DAGPlan,DAGPlanningRequest
from dag.planner import DAGPlanner
from service import dag_runtime
from conversation.session import ContextSession
from conversation.intent_policy import IntentPolicy
from tests.test_context_session import settings
from tests.test_coreference_rules import snapshot,entity
from conversation.models import ConversationEvent


def test_single_goal_of_resource_type_can_use_current_verified_selection():
    """复合请求只有一个门店目标时，可把本轮已核验页面选择绑定到该目标。"""
    from conversation.resolver import resolve
    from tests.test_coreference_rules import presentation

    query = '查询松风食堂电话并查看优惠券'
    snap = snapshot([entity('store', 'store-a')], [presentation(ids=('store-a',))])
    resolution = resolve(
        query,
        snap,
        {'presentationId': 'list-a', 'version': 1, 'ordinal': 1},
        source_id='current-source',
    )
    session = ContextSession(
        snap,
        'run',
        settings(),
        current_source_id='current-source',
        resolution=resolution,
    )
    goals = (
        DAGGoal('store', '查门店电话', '查询松风食堂电话', 'planned', 'store_info', 'query'),
        DAGGoal('coupon', '查看优惠券', '查看优惠券', 'planned', 'coupon', 'query'),
    )
    value = DAGPlan(
        'plan',
        'synthetic',
        'context-r1',
        (
            DAGTask('detail', 'store_info', 'get_store_detail', {'storeId': 'store-a'}, goal_ids=('store',)),
            DAGTask('coupons', 'coupon', 'query_coupon', {}, goal_ids=('coupon',)),
        ),
        goals,
    )

    result = dag_runtime.context_plan_evidence(value, session, IntentPolicy.load(), query)

    assert result['errors'] == []
    assert {(row['goal_ref'], row['resource_id']) for row in result['objects']} == {('store', 'store-a')}


def test_current_selection_never_spreads_across_two_same_type_goals():
    """复合请求有两个门店目标时，页面选择不能同时替两个目标提供对象证明。"""
    from conversation.resolver import resolve
    from tests.test_coreference_rules import presentation

    query = '查询甲店电话并查询乙店地址'
    snap = snapshot([entity('store', 'store-a')], [presentation(ids=('store-a',))])
    resolution = resolve(
        query,
        snap,
        {'presentationId': 'list-a', 'version': 1, 'ordinal': 1},
        source_id='current-source',
    )
    session = ContextSession(snap, 'run', settings(), current_source_id='current-source', resolution=resolution)
    goals = (
        DAGGoal('first', '查甲店', '查询甲店电话', 'planned', 'store_info', 'query'),
        DAGGoal('second', '查乙店', '查询乙店地址', 'planned', 'store_info', 'query'),
    )
    value = DAGPlan(
        'plan',
        'synthetic',
        'context-r1',
        (
            DAGTask('first-detail', 'store_info', 'get_store_detail', {'storeId': 'store-a'}, goal_ids=('first',)),
            DAGTask('second-detail', 'store_info', 'get_store_detail', {'storeId': 'store-a'}, goal_ids=('second',)),
        ),
        goals,
    )

    result = dag_runtime.context_plan_evidence(value, session, IntentPolicy.load(), query)

    assert 'goal_object_mismatch' in result['errors']


@pytest.mark.parametrize('explicit',[False,True])
def test_task_purchase_goal_cannot_add_unrequested_payment_node(explicit):
    """只要求购买和投诉时不能插入支付停点；明确支付的原目标仍须原凭证链及单独确认。"""
    session=ContextSession(snapshot([]),'run',settings(),task_run_ids={'run'})
    goal=DAGGoal('buy','购买','购买套餐deal-a，数量1份'+('并模拟支付' if explicit else ''),'planned','group_buy_order','purchase')
    task=DAGTask('pay','group_buy_order','pay_mock_order',{},requires_confirmation=True,goal_ids=('buy',))
    value=DAGPlan('plan','synthetic','test',(task,),(goal,))
    result=dag_runtime.context_plan_evidence(value,session,IntentPolicy.load(),goal.source)
    assert ('goal_payment_not_requested' in result['errors']) is (not explicit),'购买目的不能自动扩大为支付目标'


@pytest.mark.parametrize('origin,valid',[('original',True),('missing',False)])
def test_saved_plan_revalidation_keeps_original_goal_source(origin,valid):
    """确认轮重校验原计划不能声称对象来自“确认”文字；来源丢失必须拒绝，不伪造新证据。"""
    assert 'origin_source_id' in inspect.signature(dag_runtime.context_plan_evidence).parameters,'保存计划缺少原目标来源绑定'
    query='查询 store-a'
    events=(ConversationEvent(source_id='original',turn_seq=1,event_seq=0,run_id='run',trace_id='first',kind='user',body={'text':query}),
        ConversationEvent(source_id='confirmation',turn_seq=2,event_seq=0,run_id='run',trace_id='next',kind='user',body={'text':'确认'}))
    session=ContextSession(snapshot([],events=events),'run',settings(),current_source_id='confirmation',task_run_ids=frozenset({'run'}))
    goal=DAGGoal('g1','查门店',query,'planned','store_info','query')
    saved=DAGPlan('plan','synthetic-test','context-r1',
        (DAGTask('read','store_info','get_store_detail',{'storeId':'store-a'},goal_ids=('g1',)),),(goal,))
    result=dag_runtime.context_plan_evidence(saved,session,IntentPolicy.load(),query,origin_source_id=origin)
    if valid:
        assert result['errors']==[] and result['objects'][0]['source_refs']==['original:0']
    else:
        assert 'goal_source_not_grounded' in result['errors']


def plan(first_tool='get_store_detail',first_purpose='query'):
    """两个门店分别属于两个原文目标，模型不能用页面全局storeId覆盖另一目标。"""
    assert 'purpose' in inspect.signature(DAGGoal).parameters,'CC-09 DAG尚未关联目标目的'
    goals=(DAGGoal('g1','查A','查询 store-a','planned',intent='store_info',purpose=first_purpose),
           DAGGoal('g2','查B','查询 store-b','planned',intent='store_info',purpose='query'))
    return DAGPlan('synthetic','synthetic-test','context-r1',(
        DAGTask('a','store_info',first_tool,{'storeId':'store-a'},goal_ids=('g1',)),
        DAGTask('b','store_info','get_store_detail',{'storeId':'store-b'},goal_ids=('g2',))),goals)


def test_each_goal_resolves_own_object_and_cannot_use_other_goal():
    """相同快照中分别解析目标原文，只向各自目标附加对象证明。"""
    assert hasattr(dag_runtime,'context_plan_evidence'),'CC-09 尚未实现逐目标计划核验'
    session=ContextSession(snapshot([entity('store','store-a'),entity('store','store-b')]),'run',settings())
    result=dag_runtime.context_plan_evidence(plan(),session,IntentPolicy.load(),'查询 store-a；查询 store-b')
    assert result['errors']==[]
    assert {(row['goal_ref'],row['resource_id']) for row in result['objects']}=={('g1','store-a'),('g2','store-b')}
    wrong=plan();wrong=DAGPlan(wrong.plan_id,wrong.planner_model,wrong.planner_version,
        (DAGTask('a','store_info','get_store_detail',{'storeId':'store-b'},goal_ids=('g1',)),wrong.tasks[1]),wrong.goals)
    rejected=dag_runtime.context_plan_evidence(wrong,session,IntentPolicy.load(),'查询 store-a；查询 store-b')
    assert 'goal_object_mismatch' in rejected['errors']


def test_goal_query_cannot_plan_prepare_or_submit():
    """任意节点越类或读目标尝试准备，整图先拒绝，不能先执行无害节点掩盖违规。"""
    assert hasattr(dag_runtime,'context_plan_evidence'),'CC-09 尚未实现逐目标计划核验'
    session=ContextSession(snapshot([]),'run',settings())
    result=dag_runtime.context_plan_evidence(plan('prepare_complaint'),session,IntentPolicy.load(),'查询 store-a；查询 store-b')
    assert 'goal_tool_not_allowed' in result['errors']


def test_completed_graph_publishes_each_resource_once_with_latest_causal_facts():
    """同券随建单和支付返回不能变两张卡；按依赖关系保留支付事实，独立优惠券结果也必须展示。"""
    tasks=(DAGTask('pay','group_buy_order','pay_mock_order',{},('create',)),
        DAGTask('create','group_buy_order','create_group_buy_order',{}),
        DAGTask('coupons','coupon','query_coupon',{}))
    value=DAGPlan('synthetic','synthetic','test',tasks,());events=[]
    state={'completedTasks':{'create':{'vouchers':[{'publicId':'voucher-a','status':'UNPAID'}]},
        'pay':{'vouchers':[{'publicId':'voucher-a','status':'VALID'}]},'coupons':{'coupons':[{'publicId':'coupon-a'}]}}}
    class Projection:
        """只缩减本测试卡片字段，实际生产卡片Schema由状态机及真实Spring验收另测。"""
        def _card(self,kind,row,action):
            """保存资源身份和当前事实，不能从测试投影生成业务执行或授权。"""
            return dict(cardType=kind,resourceId=row['publicId'],data=dict(row))
    async def emit(kind,payload):
        """收集生产汇总函数实际输出，不向数据库伪造业务成功。"""
        events.append(payload['card'])
    messages=asyncio.run(dag_runtime._publish_read_results(Projection(),state,value,emit))
    assert [(row['cardType'],row['resourceId']) for row in events]==[('voucher','voucher-a'),('coupon','coupon-a')]
    assert events[0]['data']['status']=='VALID' and any('优惠券' in row for row in messages)


def test_context_planner_uses_real_budget_and_parses_goal_purpose():
    """实际Planner入口使用固定会话请求包装，目标intent/purpose不能被旧解析器丢弃。"""
    assert 'context_session' in inspect.signature(DAGPlanningRequest).parameters,'CC-09 Planner尚未接入固定会话'
    calls=[];result=plan()
    class Model:
        """只替代模型网络，保留完整生产规划和结构校验。"""
        _default_params={'model':'synthetic-test','temperature':0,'stream':False}
        async def ainvoke(self,messages,**kwargs):
            """模型返回完整逐目标计划，不输出资源授权。"""
            calls.append((messages,kwargs));payload=asdict(result)
            return SimpleNamespace(content=json.dumps({'goals':payload['goals'],'tasks':payload['tasks']}))
    session=ContextSession(snapshot([]),'run',settings(window_tokens=200000))
    actual=asyncio.run(DAGPlanner(Model()).plan(DAGPlanningRequest('查询 store-a；查询 store-b','trace',(),context_session=session)))
    assert actual.goals[0].intent=='store_info' and actual.goals[0].purpose=='query'
    assert len(calls)==1 and calls[0][1]['max_tokens']==200 and session.observations[-1]['callsite']=='plan'


def test_planner_prompt_separates_intent_tool_and_purchase_phase():
    """真实模型把工具名填进任务意图并提前用pay目的；提示必须区分标签、工具和阶段。"""
    session=ContextSession(snapshot([]),'run',settings(window_tokens=200000))
    request=DAGPlanningRequest('购买套餐deal-a，数量1份并模拟支付；查询优惠券','trace',(),context_session=session)
    prompt=DAGPlanner(SimpleNamespace())._build_prompt(request)
    assert 'task.intent不是工具名' in prompt
    assert '初始purpose必须为purchase' in prompt
    assert '优惠券查询使用query_coupon' in prompt


def test_context_planner_declares_per_goal_tool_policy_and_association():
    """复合查询不得把全局工具并集当逐目标权限；生成端须看到执行端同源的权限表。"""
    session=ContextSession(snapshot([]),'run',settings(window_tokens=200000))
    request=DAGPlanningRequest('分别查询优惠券和订单','trace',(),context_session=session)
    prompt=DAGPlanner(SimpleNamespace())._build_prompt(request)
    context=json.JSONDecoder().raw_decode(prompt.split('本次请求上下文：\n',1)[1])[0]
    expected={intent:row['purposes'] for intent,row in IntentPolicy.load().rules.items()
              if intent in context['allowed_intents']}
    assert context.get('goal_tool_catalog') == expected
    assert 'goal_ids只列本工具实际服务的目标' in prompt
    assert '不能将全部目标ID复制到每个任务' in prompt
    # 现有购买目标包含建单后的独立支付确认；提示不能因初始purchase工具表漏掉后续支付。
    assert 'purchase目标的后续支付阶段' in prompt
    assert 'pay_mock_order' in prompt


def test_legacy_planner_does_not_receive_context_tool_catalog():
    """原2.0规划保持原契约，上下文权限提示只进入显式接入的新流程。"""
    request=DAGPlanningRequest('分别查询优惠券和订单','trace',())
    prompt=DAGPlanner(SimpleNamespace())._build_prompt(request)
    assert 'goal_tool_catalog' not in prompt


def test_goal_cannot_invent_reason_or_turn_party_size_into_quantity():
    """节点自由文本须取自对应目标，另一目标的原因或用餐人数不能变成写入参数。"""
    session=ContextSession(snapshot([]),'run',settings())
    goal=DAGGoal('g1','退款','申请退款 voucher-a','planned','refund_after_sale','prepare_refund')
    task=DAGTask('submit','refund_after_sale','request_refund',{'voucherId':'voucher-a','reason':'模型编造原因'},requires_confirmation=True,goal_ids=('g1',))
    value=DAGPlan('plan','synthetic-test','context-r1',(task,),(goal,))
    assert 'goal_text_not_grounded' in dag_runtime.context_plan_evidence(value,session,IntentPolicy.load(),goal.source)['errors']


def test_preparation_grant_cannot_cross_goal_and_quantity_cannot_come_from_inventory():
    """合法依赖和工具名仍不能借另一目标的凭证；库存不是用户购买份数。"""
    session=ContextSession(snapshot([]),'run',settings());policy=IntentPolicy.load()
    goals=(DAGGoal('g1','退款一','退款 voucher-a 原因行程变化','planned','refund_after_sale','prepare_refund'),
        DAGGoal('g2','退款二','退款 voucher-a 原因行程变化','planned','refund_after_sale','prepare_refund'))
    tasks=(DAGTask('prepare','refund_after_sale','prepare_refund',{'voucherId':'voucher-a'},goal_ids=('g1',)),
        DAGTask('submit','refund_after_sale','request_refund',{'voucherId':'${prepare.voucherId}',
            'reason':'行程变化','confirmationGrantId':'${prepare.confirmationGrantId}'},('prepare',),True,('g2',)))
    plan=DAGPlan('plan','synthetic-test','context-r1',tasks,goals)
    assert 'goal_authorization_mismatch' in dag_runtime.context_plan_evidence(plan,session,policy,goals[0].source)['errors']
    goal=DAGGoal('buy','购买','购买 deal-a 2份','planned','group_buy_order','purchase')
    quote=DAGTask('quote','group_buy_order','create_purchase_quote',{'dealId':'deal-a','quantity':'${detail.inventory}'},('detail',),goal_ids=('buy',))
    plan=DAGPlan('plan','synthetic-test','context-r1',(quote,),(goal,))
    assert 'goal_quantity_not_grounded' in dag_runtime.context_plan_evidence(plan,session,policy,goal.source)['errors']
