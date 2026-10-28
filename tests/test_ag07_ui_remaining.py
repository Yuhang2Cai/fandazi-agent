"""AG07获批剩余续验的费用、顺序和原会话身份守卫；仅合成离线数据。"""
import copy
import httpx
import pytest


def test_remaining_limit_rejects_twenty_first_send(tmp_path):
    """20配置须进入真实共享守卫；第21次在网络前拒绝且不返还额度。"""
    from tests.ag07_operations.ui_runtime import model_limit
    from tests.ag07_operations.ui_send_guard import SendGuard
    assert model_limit({'AG07_MODEL_SEND_LIMIT':'20'})==20
    gate=SendGuard(tmp_path/'sends',{'model.example.invalid'},20)
    request=httpx.Request('POST','https://model.example.invalid/v1')
    for _ in range(20):gate.reserve(request,'httpx')
    with pytest.raises(RuntimeError,match='send_budget_exhausted'):gate.reserve(request,'httpx')
    assert gate.snapshot()['reserved']==20 and gate.snapshot()['failed']


def test_remaining_journey_cannot_repeat_prepare_or_expand(tmp_path):
    """仅剩余五阶段合计4文本1确认；不能以续验名义重发第一购买输入。"""
    from tests.ag07_operations.ui_journey import Journey
    assert 'profile' in __import__('inspect').signature(Journey).parameters, '缺少独立剩余阶段配置'
    gate=Journey(tmp_path/'journey',profile='remaining')
    with pytest.raises(ValueError):gate.begin('prepare')
    for phase in ('correct','fresh','confirm','refund','saturation'):
        gate.begin(phase);gate.end(phase,{'reserved':20,'failed':False},evidence_complete=True)
    assert gate.inputs==4 and gate.confirmations==1
    with pytest.raises(ValueError):gate.begin('fresh')
    failed=Journey(tmp_path/'failed',profile='remaining');failed.begin('correct')
    with pytest.raises(ValueError):failed.end('correct',{'reserved':21,'failed':False},evidence_complete=True)
    with pytest.raises(ValueError):failed.begin('fresh')


def test_resume_requires_original_scope_task_run_and_unchanged_orders():
    """恢复不是重新建会话；任一身份变化、缺旧任务、订单或授权变化都阻止模型激活。"""
    from tests.ag07_operations import ui_facts
    assert hasattr(ui_facts,'verify_resume'), '缺少原会话恢复身份守卫'
    scope={'userId':'7','sessionId':'s','conversationEpoch':'e'}
    facts={'orders':[{'public_id':'historical'}], 'grants':[{'grant_id':'g','consumed':False,'revoked':False}],
           'tasks':[{'conversation_task_id':'t','epoch':'e','intent':'group_buy_order','lifecycle':'active'}],
           'runs':[{'run_id':'r','snapshot':{'runId':'r','conversationTaskId':'t','status':'waiting_confirmation'}}]}
    ui_facts.verify_resume(scope,dict(scope),facts,copy.deepcopy(facts))
    for field in scope:
        changed=dict(scope);changed[field]='other'
        with pytest.raises(ValueError):ui_facts.verify_resume(scope,changed,facts,copy.deepcopy(facts))
    for field in ('orders','grants','tasks','runs'):
        changed=copy.deepcopy(facts);changed[field]=[]
        with pytest.raises(ValueError):ui_facts.verify_resume(scope,dict(scope),facts,changed)


def test_resume_compares_sql_native_values_to_saved_evidence():
    """数据库Decimal/时间和JSON历史字符串应按同一表示比较，真实金额改变仍拒绝。"""
    from decimal import Decimal
    from datetime import datetime
    from tests.ag07_operations.ui_facts import verify_resume
    scope={'userId':'7','sessionId':'s','conversationEpoch':'e'}
    previous={'orders':[{'public_id':'old','total_amount':'88.00','paid_at':'2026-10-27 00:00:00'}],
        'grants':[{'grant_id':'g','amount':'88.00','consumed':False,'revoked':False}],
        'tasks':[{'conversation_task_id':'t','epoch':'e','intent':'group_buy_order','lifecycle':'active'}],
        'runs':[{'run_id':'r','snapshot':{'runId':'r','conversationTaskId':'t','status':'waiting_confirmation'}}]}
    current=copy.deepcopy(previous)
    current['orders'][0].update(total_amount=Decimal('88.00'),paid_at=datetime(2026,10,27))
    current['grants'][0]['amount']=Decimal('88.00')
    verify_resume(scope,scope,previous,current)
    current['orders'][0]['total_amount']=Decimal('176.00')
    with pytest.raises(ValueError,match='resume_business_or_grant_changed'):verify_resume(scope,scope,previous,current)
