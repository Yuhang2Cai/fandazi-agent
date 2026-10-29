"""知识和业务组合的规划边界：提示遵循原目标策略，非法目的与参数仍由原校验器拒绝。"""
from dataclasses import replace
import pytest
from dag.planner import DAGPlanner, DAGPlannerError
from tests.test_dag_planner import planning_request


def test_only_initial_goal_clarification_can_leave_one_remaining_goal():
    """用户明确缩小未执行复合目标后可以只剩知识目标；初次复合入口仍不能凭单目标冒充复合。"""
    import asyncio
    import inspect
    from dag.models import DAGPlanningRequest
    from tests.test_dag_planner import FakePlannerModel
    assert 'goal_clarification' in inspect.signature(DAGPlanningRequest).parameters,'缺少初始目标澄清的可信规划标志'
    payload={'goals':[dict(goal_id='g1',description='退款条件',source='说明退款条件',disposition='planned')],
        'tasks':[dict(task_id='faq',intent='faq',tool='query_faq',arguments={'question':'退款条件'},goal_ids=['g1'])]}
    planner=DAGPlanner(FakePlannerModel(payload=payload))
    with pytest.raises(DAGPlannerError,match='2 至 8'):
        asyncio.run(planner.plan(planning_request()))
    request=replace(planning_request(),goal_clarification=True)
    assert len(asyncio.run(planner.plan(request)).goals)==1
    assert '明确取消' in planner._build_prompt(request) and '1至8' in planner._build_prompt(request)


def test_context_prompt_explicitly_separates_general_rule_from_personal_action():
    """复合规划须与单目标一致：平台规则属于faq/explain，不能借退款或投诉类触发准备动作。"""
    planner=DAGPlanner(None)
    request=replace(planning_request(),context_session=object())
    prompt=planner._build_prompt(request)
    assert '一般平台规则、使用流程和能力说明属于faq/explain' in prompt
    assert 'query_faq的arguments使用question字段' in prompt
    assert '本人具体对象的资格、状态或申请' in prompt


def test_refund_explain_remains_invalid_after_prompt_fix():
    """保存线上失败结构的最小反例；不得通过放宽类内目的或自动重写标签让错误规划过关。"""
    goals=[dict(goal_id='g1',description='说明条件',source='说明退款条件',disposition='planned',intent='refund_after_sale',purpose='explain'),
           dict(goal_id='g2',description='查订单',source='查询我的订单',disposition='planned',intent='group_buy_order',purpose='query')]
    with pytest.raises(DAGPlannerError,match='目标缺少合法类内目的'):
        DAGPlanner._parse_goals(goals,context_enabled=True)


def test_new_purchase_payment_share_one_goal_without_expanding_payment_schema():
    """线上模型将同一新订单的支付拆成独立目标并添加ruleVersion；提示须明确已有依赖与字段约束。"""
    prompt=DAGPlanner(None)._build_prompt(replace(planning_request(),context_session=object()))
    assert '同一新购买后的支付属于同一个purchase目标' in prompt
    assert 'pay_mock_order的arguments只能含orderId和confirmationGrantId' in prompt
    assert '该目标的source覆盖购买及后续支付的完整连续子句' in prompt
