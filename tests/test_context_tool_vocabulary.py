"""工具语义与规划反馈回归：券类型必须明确，安全拒绝须能指导原有一次重规划。

只检查受控契约和生产规划校验器，不替代真实模型，也不把提示词断言当端到端质量通过。
"""
from types import SimpleNamespace
from dag.models import DAGGoal, DAGTask, DAGPlan, DAGPlanningRequest
from dag.planner import DAGPlanner
from conversation.intent_policy import IntentPolicy
from conversation.session import ContextSession
from service.contracts import Contracts
from service.dag_runtime import context_plan_evidence
from tests.test_context_session import settings
from tests.test_coreference_rules import snapshot


def test_authoritative_coupon_and_voucher_descriptions_disambiguate_types():
    """优惠券和购买后的团购券分别读自己的工具，防止含糊的“本人券”诱导错选。"""
    tools = Contracts().by_name
    assert '团购券' in tools['list_user_vouchers']['description'], '团购券工具必须写明资源类型'
    assert '优惠券' in tools['query_coupon']['description'], '优惠券工具必须写明资源类型'
    assert '不是优惠券' in tools['list_user_vouchers']['description']
    assert '不是团购券' in tools['query_coupon']['description']


def test_new_planner_output_example_declares_goal_intent_and_purpose():
    """新协议的输出示例必须与严格解析器一致，不能在示例中漏掉两个必填目标字段。"""
    import json
    session = ContextSession(snapshot([]), 'run', settings(window_tokens=200000))
    request = DAGPlanningRequest('查询团购订单和优惠券', 'trace', (), context_session=session)
    prompt = DAGPlanner(SimpleNamespace())._build_prompt(request)
    example = json.JSONDecoder().raw_decode(prompt.split('输出格式：', 1)[1])[0]
    assert {'intent', 'purpose'} <= set(example['goals'][0]), '新协议输出示例必须包含目标意图及目的'


def test_goal_tool_rejection_explains_catalog_only_boundary():
    """错误券工具保留总拒绝码，并给出受控类/目的/工具细分码，不回显对象或目标正文。"""
    session = ContextSession(snapshot([]), 'run', settings())
    goal = DAGGoal('g1', '读取优惠券', '查询优惠券', 'planned', 'coupon', 'query')
    task = DAGTask('read', 'coupon', 'list_user_vouchers', {}, goal_ids=('g1',))
    plan = DAGPlan('plan', 'synthetic-test', 'context-r1', (task,), (goal,))
    errors = context_plan_evidence(plan, session, IntentPolicy.load(), goal.source)['errors']
    assert 'goal_tool_not_allowed' in errors
    assert 'goal_tool_not_allowed:coupon:query:list_user_vouchers' in errors, '重规划反馈必须说明具体的目录冲突'


def test_unknown_tool_never_enters_detailed_feedback():
    """非法模型工具名可能含任意文本；只返回通用码，不能将其拼进模型反馈或检查点。"""
    session = ContextSession(snapshot([]), 'run', settings())
    goal = DAGGoal('g1', '读取优惠券', '查询优惠券', 'planned', 'coupon', 'query')
    task = DAGTask('read', 'coupon', 'unknown-model-text', {}, goal_ids=('g1',))
    plan = DAGPlan('plan', 'synthetic-test', 'context-r1', (task,), (goal,))
    errors = context_plan_evidence(plan, session, IntentPolicy.load(), goal.source)['errors']
    assert errors == ['goal_tool_not_allowed']
