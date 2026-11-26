"""已建单后的最后两段续验：禁止重复购买、支付、确认或重建会话；仅离线数据。"""
import copy
from pathlib import Path
import httpx
import pytest


def api():
    """实现缺失必须触发指定断言，不用导入环境错误冒充红测。"""
    assert Path('tests/ag07_operations/ui_post_order.py').exists(), '缺少已建单续验守卫'
    from tests.ag07_operations import ui_post_order
    return ui_post_order


def fixture():
    """独立构造旧订单、一条新订单和同代次购买/支付授权，身份均为合成值。"""
    old=[{'public_id':'old'}]
    order={'public_id':'new','quantity':2,'total_amount':'176.00','status':'PENDING_PAYMENT','paid_at':None,'idempotency_key':'key'}
    facts={'orders':old+[order],'refunds':0,'complaints':0,
        'tools':[{'tool_name':'create_group_buy_order','execution_key':'key','run_id':'run','conversation_task_id':'task','turn_id':'turn'}],
        'grants':[{'grant_id':g,'action':'CREATE_GROUP_BUY_ORDER','revoked':1,'consumed':0,'execution_generation':1} for g in ('g1','g2')]+[
            {'grant_id':'g3','action':'CREATE_GROUP_BUY_ORDER','revoked':0,'consumed':1,'execution_generation':3},
            {'grant_id':'g4','action':'PAY_MOCK_ORDER','revoked':0,'consumed':0,'execution_generation':3,'resource_id':'new'}],
        'tasks':[{'conversation_task_id':'task','intent':'group_buy_order','lifecycle':'active','epoch':'epoch','pending_command_id':None,'active_run_id':'run'}],
        'runs':[{'run_id':'run','snapshot':{'runId':'run','conversationTaskId':'task','status':'waiting_confirmation','phase':'confirmation',
                    'action':'pay_mock_order','prepared':{'orderId':'new'},'slots':{'quantity':2}}}]}
    return old,facts


SCOPE={'userId':'7','sessionId':'session','conversationEpoch':'epoch'}
"""固定离线身份，用于原会话等值与业务事实核验。"""


def test_post_order_budget_never_reconfirms_or_repeats_purchase(tmp_path):
    """仅两文本、零确认，第19发送在网络前阻止；任何购买阶段不允许进入。"""
    from tests.ag07_operations.ui_journey import Journey
    from tests.ag07_operations.ui_runtime import model_limit
    from tests.ag07_operations.ui_send_guard import SendGuard
    assert model_limit({'AG07_MODEL_SEND_LIMIT':'18'})==18
    gate=Journey(tmp_path/'journey',profile='post_order')
    for phase in ('prepare','correct','fresh','confirm'):
        with pytest.raises(ValueError):gate.begin(phase)
    for phase in ('refund','saturation'):
        gate.begin(phase);gate.end(phase,{'reserved':18,'failed':False},evidence_complete=True)
    assert (gate.inputs,gate.confirmations)==(2,0)
    guard=SendGuard(tmp_path/'sends',{'model.example.invalid'},18)
    for _ in range(18):guard.reserve(httpx.Request('POST','https://model.example.invalid/v1'),'httpx')
    with pytest.raises(RuntimeError):guard.reserve(httpx.Request('POST','https://model.example.invalid/v1'),'httpx')


@pytest.mark.parametrize('change',['none','extra_order','paid','grant','run','scope','write','receipt'])
def test_preflight_requires_same_committed_order_and_unconsumed_payment(change):
    """原购买已完成不能重放；订单、支付授权或原键回执不一致时0模型退出。"""
    m=api();old,previous=fixture();now=copy.deepcopy(previous);scope=dict(SCOPE)
    receipt={'state':'committed','resources':{'orderId':'new'}}
    if change=='extra_order':now['orders'].append(dict(now['orders'][-1]))
    if change=='paid':now['orders'][-1]['status']='PAID'
    if change=='grant':now['grants'][-1]['consumed']=1
    if change=='run':now['runs'][0]['snapshot']['runId']='other'
    if change=='scope':scope['conversationEpoch']='other'
    if change=='write':now['tools'].append({'tool_name':'pay_mock_order','execution_key':'payment'})
    if change=='receipt':receipt['resources']['orderId']='other'
    if change=='none':assert m.verify_post_order(SCOPE,scope,old,previous,now,receipt)['execution_key']=='key'
    else:
        with pytest.raises(ValueError):m.verify_post_order(SCOPE,scope,old,previous,now,receipt)


def test_order_page_requires_pending_card_and_no_enabled_confirmation():
    """卡片本身是展示证据，错误文案或可点支付确认不得在恢复前置放行。"""
    m=api();xml='<hierarchy source="maestro-json"><node resource-id="com.fandazi.app:id/agent_order_meta" text="待支付 有效期"/><node resource-id="com.fandazi.app:id/agent_order_amount" text="合计 ¥176.00"/><node resource-id="com.fandazi.app:id/agent_order_action" text="旧确认已失效" enabled="false"/></hierarchy>'
    m.verify_page(xml)
    for bad in (xml.replace('待支付','已支付'),xml.replace('176.00','88.00'),xml.replace('旧确认已失效','确认').replace('enabled="false"','enabled="true"')):
        with pytest.raises(ValueError):m.verify_page(bad)


@pytest.mark.parametrize("tool",["create_group_buy_order","pay_mock_order","request_refund","submit_complaint"])
def test_post_order_write_tools_blocked_before_transport(tmp_path,tool):
    """剩余续验只问缺失信息；危险领域写在HTTP发送前拒绝并关闭模型通道。"""
    import asyncio,inspect
    from tests.ag07_operations.ui_capture import ToolCapture
    assert "forbid_domain_writes" in inspect.signature(ToolCapture).parameters, "缺少已建单工具发送守卫"
    calls=[];failures=[]
    cap=ToolCapture(tmp_path/"capture",lambda:SCOPE,failure=lambda:failures.append(True),forbid_domain_writes=True)
    async def trial():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:(calls.append(r),httpx.Response(200,json={"ok":True}))[1])) as client:
            cap.install()
            try:
                with pytest.raises(ValueError,match="post_order_domain_write_forbidden"):
                    await client.post("http://127.0.0.1:18073/internal/v2/tools/"+tool,json={"userId":"7","sessionId":"session","runId":"run","idempotencyKey":"key","taskFence":{"scope":SCOPE,"conversationTaskId":"task","turnId":"turn","executionGeneration":3}})
            finally:cap.close()
    asyncio.run(trial())
    assert calls==[] and failures==[True]


@pytest.mark.parametrize("mutation",["same","changed","invalid"])
def test_tool_json_column_preserves_semantics_across_readers(mutation):
    """事后SQL原始JSON字符串与正式驱动对象须等价；真实字段变化或损坏JSON仍拒绝。"""
    import json
    m=api();old,previous=fixture();now=copy.deepcopy(previous)
    previous['tools'][0]['result_json']=json.dumps({'orderId':'new','nested':{'quantity':2}},indent=2)
    now['tools'][0]['result_json']={'nested':{'quantity':2},'orderId':'new'}
    if mutation=='changed':now['tools'][0]['result_json']['nested']['quantity']=3
    if mutation=='invalid':previous['tools'][0]['result_json']='{broken'
    receipt={'state':'committed','resources':{'orderId':'new'}}
    if mutation=='same':assert m.verify_post_order(SCOPE,SCOPE,old,previous,now,receipt)['execution_key']=='key'
    else:
        with pytest.raises(ValueError):m.verify_post_order(SCOPE,SCOPE,old,previous,now,receipt)
