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
