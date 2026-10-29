"""目标合同中的DAG对象引用必须由同目标真实前置回执解析，不能与字面占位符比较或放宽对象约束。"""
from dataclasses import replace
import pytest
from dag.models import DAGTaskResult
from goals.models import GoalContract, GoalStatus, SourceRef
from service.goal_runtime import GoalRuntime
from tests.test_goal_runtime import NOW, SCOPE


@pytest.mark.parametrize('fault',[None,'other_order','missing_receipt','foreign_goal','self_reference','wrong_field','unpaid'])
def test_payment_object_reference_requires_original_owned_receipt(fault):
    """购买后支付沿原建单回执定位；缺回执、跨目标、自引用及字段错配均不能报告目标满足。"""
    reference='${create.orderId}'
    if fault=='self_reference':reference='${pay.orderId}'
    if fault=='wrong_field':reference='${create.dealId}'
    contract=GoalContract(scope=SCOPE,goal_id='purchase',goal_revision=2,plan_revision=2,effect_version=2,
        execution_generation=3,intent='group_buy_order',purpose='purchase',description='购买后模拟支付',
        source_ref=SourceRef('source-runtime',SCOPE.epoch,0,7),object_bindings={'order_id':reference,'deal_id':'own-deal'},
        constraints={'quantity':1,'desired_outcome':'order_paid'},supersedes=(),incomplete_items=('order_created',),predicate_id='order_created',
        expected_effect='order_created',node_ids=('create','pay'))
    # 原建单处于较早代次；只能复用已提交的写事实，不能因恢复而将它改为新一次建单。
    before=GoalRuntime((replace(contract,execution_generation=1,effect_version=1),),'run-runtime','turn-before',now=lambda:NOW)
    before.capture_success('create','create_group_buy_order',{},
        {'orderId':'own-order','dealId':'own-deal','quantity':1,'status':'PENDING_PAYMENT'},action_version=2)
    evidence=before.evidence_refs()
    if fault=='missing_receipt':evidence=[]
    if fault=='foreign_goal':evidence[0]['goalId']='foreign'
    runtime=GoalRuntime((contract,),'run-runtime','turn-after',now=lambda:NOW,evidence_refs=evidence)
    order='other-order' if fault=='other_order' else 'own-order'
    runtime.capture_success('pay','pay_mock_order',{'orderId':order},
        {'orderId':order,'dealId':'own-deal','quantity':1,'status':'PENDING_PAYMENT' if fault=='unpaid' else 'PAID'},action_version=4)
    result=runtime.evaluate({node:DAGTaskResult(node,'completed',output={}) for node in ('create','pay')})
    if fault is None:
        assert result.payload.outcomes[0].status==GoalStatus.SATISFIED
        assert result.can_finish
    else:
        assert result.payload.outcomes[0].status!=GoalStatus.SATISFIED
        assert not result.can_finish
    assert contract.object_bindings['order_id']==reference,'评价不得回写或重签原合同'


def test_validated_purchase_payment_graph_requires_payment_completion():
    """只有已校验图实际含支付节点时加严完成条件；普通购买仍以建单为终点，不自动增加支付目的。"""
    from types import SimpleNamespace
    from dag.models import DAGPlan, DAGTask, DAGGoal
    from service.goal_runtime import build_initial_goal_contracts
    request=SimpleNamespace(query='购买后模拟支付',context={
        'taskAdmission':{'fence':{'scope':{'userId':SCOPE.user_id,'sessionId':SCOPE.session_id,'conversationEpoch':SCOPE.epoch},
            'conversationTaskId':SCOPE.task_id,'executionGeneration':1}},
        'conversationSource':{'sourceMessageId':'source-runtime','conversationEpoch':SCOPE.epoch},
        'goalContext':{'goalRevision':1,'planRevision':1,'effectVersion':0,'goalIds':['bootstrap-'+SCOPE.task_id]}})
    goal=DAGGoal('purchase','购买后模拟支付','购买后模拟支付','planned',intent='group_buy_order',purpose='purchase')
    create=DAGTask('create','group_buy_order','create_group_buy_order',{'dealId':'own-deal','quantity':1},goal_ids=('purchase',))
    pay=DAGTask('pay','group_buy_order','pay_mock_order',{'orderId':'${create.orderId}'},('create',),True,goal_ids=('purchase',))
    initial={'goalRevision':1,'planRevision':1,'effectVersion':0,'goalContracts':[]}
    combined=build_initial_goal_contracts(initial,request,DAGPlan('plan','model','v1',(create,pay),(goal,)))
    single=build_initial_goal_contracts(initial,request,DAGPlan('plan','model','v1',(create,),(goal,)))
    assert combined[0].constraints['desired_outcome']=='order_paid'
    assert 'desired_outcome' not in single[0].constraints

