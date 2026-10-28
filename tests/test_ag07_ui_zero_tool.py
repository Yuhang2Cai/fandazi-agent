"""退款待原因的合法零工具路径与末段零模型控制；全部为离线守卫测试。"""
import copy
import httpx
import pytest


def evidence():
    """构造可追溯的缺原因停点和完整零增量账本，不靠空日志单独判定。"""
    scope={'userId':'7','sessionId':'s','conversationEpoch':'e'}
    before={'orders':[{'public_id':'old'}],'tools':[],'refunds':0,'complaints':0}
    now=copy.deepcopy(before)
    now.update(tasks=[{'conversation_task_id':'t','epoch':'e','intent':'refund_after_sale','lifecycle':'active','awaiting_field':'reason','active_run_id':'r'}],
      turns=[{'turn_id':'z','run_id':'r','conversation_task_id':'t','epoch':'e'}],
      runs=[{'run_id':'r','snapshot':{'runId':'r','conversationTaskId':'t','intent':'refund_after_sale','status':'waiting_input','phase':'reason','slots':{'voucherId':'v'}},
       'context_snapshot':{'scope':{'user_id':'7','session_id':'s','epoch':'e'},'entities':[],'constraints':[],'corrections':[],'pending':[],'events':[]}}])
    return scope,before,now


@pytest.mark.parametrize('change',['none','ledger','orders','reason','inflight','context_call'])
def test_empty_capture_requires_authoritative_no_tool_path(change):
    """仅明确缺退款原因且工具账本/业务零变化时允许空对；不能忽略实际调用或未知写。"""
    from tests.ag07_operations.ui_facts import verify_sources
    import inspect
    assert 'zero_tool_before' in inspect.signature(verify_sources).parameters, '缺少合法零工具来源核验'
    scope,before,now=evidence()
    if change=='ledger':now['tools'].append({'tool_name':'get_order_detail'})
    if change=='orders':now['orders'].append({'public_id':'new'})
    if change=='reason':now['runs'][0]['snapshot']['slots']['reason']='already supplied'
    if change=='inflight':now['runs'][0]['snapshot']['inFlightWrite']={'state':'unknown'}
    if change=='context_call':now['runs'][0]['context_snapshot']['events'].append({'kind':'tool_call','run_id':'r'})
    if change=='none':verify_sources(now,[],scope,zero_tool_before=before)
    else:
        with pytest.raises(ValueError):verify_sources(now,[],scope,zero_tool_before=before)
    with pytest.raises(ValueError):verify_sources(now,[],scope)


def test_zero_model_budget_cannot_enable_or_send(tmp_path):
    """最后限流/取消不需要模型，额度0必须同时禁止激活和SDK发送。"""
    from tests.ag07_operations.ui_runtime import model_limit
    from tests.ag07_operations.ui_send_guard import SendGuard
    from tests.ag07_operations.ui_journey import Journey
    assert model_limit({'AG07_MODEL_SEND_LIMIT':'0'})==0
    guard=SendGuard(tmp_path/'sends',{'model.example.invalid'},0,enabled=False)
    with pytest.raises(RuntimeError):guard.enable()
    with pytest.raises(RuntimeError):guard.reserve(httpx.Request('POST','https://model.example.invalid/v1'),'httpx')
    assert guard.snapshot()['reserved']==0
    journey=Journey(tmp_path/'journey',profile='control_only')
    with pytest.raises(ValueError):journey.begin('refund')
    journey.begin('saturation');journey.end('saturation',{'reserved':0,'failed':False},evidence_complete=True)
    assert (journey.inputs,journey.confirmations)==(1,0)


def test_cancel_keeps_checkpoint_but_requires_same_task_control():
    """2.2控制保存停点而不伪改业务终态，必须有同任务cancel/apply和完整零副作用。"""
    from tests.ag07_operations.ui_facts import verify_sources
    scope,_,before=evidence();now=copy.deepcopy(before)
    now['tasks'][0]['lifecycle']='cancelled';now['tasks'][0]['awaiting_field']=None
    now['runs'][0]['snapshot']['taskControlStop']={'action':'cancel','decision':'apply'}
    verify_sources(now,[],scope,zero_tool_before=before)
    now['runs'][0]['snapshot']['taskControlStop']['action']='pause'
    with pytest.raises(ValueError):verify_sources(now,[],scope,zero_tool_before=before)


def test_control_resume_must_preserve_all_prior_facts():
    """零模型末段必须沿同一等待退款任务，不能因取消不花模型费用而放宽身份。"""
    from tests.ag07_operations.ui_facts import verify_control_resume
    scope,_,before=evidence();before['grants']=[];now=copy.deepcopy(before)
    verify_control_resume(scope,scope,before,now)
    now['tasks'][0]['awaiting_field']='voucherId'
    with pytest.raises(ValueError):verify_control_resume(scope,scope,before,now)


def test_zero_tool_readback_compares_sql_and_json_losslessly():
    """原落盘字符串与本次SQL金额/时间及JSON列表示不同，不应误报；实际金额变化仍拒绝。"""
    from decimal import Decimal
    from datetime import datetime
    from tests.ag07_operations.ui_facts import verify_sources
    scope,before,now=evidence()
    before['orders'][0].update(total_amount='176.00',created_at='2026-10-27 15:00:00')
    now['orders'][0].update(total_amount=Decimal('176.00'),created_at=datetime(2026,10,27,15))
    before['tools']=[{'result_json':'{"ok":true}'}];now['tools']=[{'result_json':{'ok':True}}]
    verify_sources(now,[],scope,zero_tool_before=before)
    now['orders'][0]['total_amount']=Decimal('177.00')
    with pytest.raises(ValueError,match='zero_tool_ledger_changed'):verify_sources(now,[],scope,zero_tool_before=before)
