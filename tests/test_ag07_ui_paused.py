"""原暂停任务续验守卫：阻止重复输入、失效确认复活和错误页面放行；仅离线合成数据。"""
import copy
from pathlib import Path
import httpx
import pytest


def api():
    """缺失实现用指定断言报错，不用导入失败代替有效红测。"""
    assert Path('tests/ag07_operations/ui_paused.py').exists(), '缺少暂停状态续验守卫'
    from tests.ag07_operations import ui_paused
    return ui_paused


def facts():
    """构造唯一原任务、两代撤销授权和未完成购买；不含真实身份或秘密。"""
    return {'orders':[{'public_id':'old','quantity':1}],
        'grants':[{'grant_id':g,'revoked':True,'consumed':False} for g in ('g1','g2')],
        'tasks':[{'conversation_task_id':'task','user_id':7,'session_id':'session','epoch':'epoch',
                  'intent':'group_buy_order','lifecycle':'paused','task_version':5,'execution_generation':2,
                  'active_run_id':'run','pending_command_id':None}],
        'runs':[{'run_id':'run','snapshot':{'runId':'run','conversationTaskId':'task','userId':'7',
                   'sessionId':'session','status':'waiting_confirmation','phase':'confirmation',
                   'slots':{'dealId':'deal','quantity':2},'executionGeneration':2,'checkpointVersion':12,
                   'conversationSource':{'sourceMessageId':'source','turnSequence':2},'taskControlStop':{'action':'pause','decision':'apply','commandId':'pause'}},
                 'context_snapshot':{'scope':{'user_id':'7','session_id':'session','epoch':'epoch'},'version':3,'events':[{'body':{'control_action':'pause'},'kind':'pending','run_id':'run','trace_id':'task-control','turn_seq':2,'event_seq':8,'source_id':'source'}],'pending':[{'phase':'confirmation','status':'paused','source_refs':['source:8'],'control_action':'pause','control_command_id':'pause','conversation_task_id':'task'}],'entities':[],'constraints':[],'corrections':[]},'context_version':3}],
        'refunds':0,'complaints':0}


SCOPE={'userId':'7','sessionId':'session','conversationEpoch':'epoch'}
"""离线固定范围，只用于交叉核验原始来源。"""


def test_paused_budget_and_no_repeated_correction(tmp_path):
    """实际第20次发送被拒绝；已执行纠正不再进入阶段，只有三文本和一次确认。"""
    from tests.ag07_operations.ui_runtime import model_limit
    from tests.ag07_operations.ui_send_guard import SendGuard
    from tests.ag07_operations.ui_journey import Journey
    assert model_limit({'AG07_MODEL_SEND_LIMIT':'19'})==19
    guard=SendGuard(tmp_path/'sends',{'model.example.invalid'},19)
    for _ in range(19):guard.reserve(httpx.Request('POST','https://model.example.invalid/v1'),'httpx')
    with pytest.raises(RuntimeError,match='send_budget_exhausted'):
        guard.reserve(httpx.Request('POST','https://model.example.invalid/v1'),'httpx')
    gate=Journey(tmp_path/'journey',profile='paused_remaining')
    for phase in ('prepare','correct','confirm'):
        with pytest.raises(ValueError):gate.begin(phase)
    for phase in ('fresh','confirm','refund','saturation'):
        gate.begin(phase);gate.end(phase,{'reserved':19,'failed':False},evidence_complete=True)
    assert (gate.inputs,gate.confirmations)==(3,1)
    with pytest.raises(ValueError):gate.begin('fresh')


def test_paused_preflight_and_resume_only_allow_control_transition():
    """恢复只增加栅栏/检查点并激活同任务；订单、授权及数量保持。"""
    module=api();old=facts();module.verify_paused(SCOPE,SCOPE,old,copy.deepcopy(old))
    restored=copy.deepcopy(old);task=restored['tasks'][0]
    task.update(lifecycle='active',task_version=6,execution_generation=3)
    state=restored['runs'][0]['snapshot'];state.update(executionGeneration=3,checkpointVersion=13,
        taskControlStop={'action':'resume','decision':'apply','commandId':'resume'})
    add_resume_context(restored)
    module.verify_restored(SCOPE,old,restored,{'reserved':0,'enabled':False,'failed':False,'closed':False})
    for key in ('orders','grants'):
        bad=copy.deepcopy(restored);bad[key].pop()
        with pytest.raises(ValueError):module.verify_restored(SCOPE,old,bad,{'reserved':0,'enabled':False,'failed':False,'closed':False})


@pytest.mark.parametrize('change',['scope','quantity','grant','consumed','duplicate','pending','generation','run','order','effect'])
def test_paused_preflight_rejects_missing_or_changed_facts(change):
    """任一身份、停点、旧确认或副作用变化均在模型启用前阻止；不得补默认值。"""
    module=api();old=facts();current=copy.deepcopy(old);scope=dict(SCOPE)
    if change=='scope':scope['conversationEpoch']='other'
    if change=='quantity':current['runs'][0]['snapshot']['slots']['quantity']=1
    if change=='grant':current['grants'][0]['revoked']=False
    if change=='consumed':current['grants'][0]['consumed']=True
    if change=='duplicate':current['tasks'].append(copy.deepcopy(current['tasks'][0]))
    if change=='pending':current['tasks'][0]['pending_command_id']='pending'
    if change=='generation':current['tasks'][0]['execution_generation']=3
    if change=='run':current['runs'][0]['run_id']='other'
    if change=='order':current['orders'].append({'public_id':'new'})
    if change=='effect':current['refunds']=1
    with pytest.raises(ValueError):module.verify_paused(SCOPE,scope,old,current)


def page(primary='恢复任务',old_enabled='false'):
    """模拟采集器派生XML，使用真实资源ID与中文语义，不依赖节点顺序。"""
    return '<hierarchy source="maestro-json">'+''.join([
        f'<node resource-id="com.fandazi.app:id/agent_task_primary_action" text="{primary}" enabled="true" />',
        '<node resource-id="com.fandazi.app:id/agent_chat_input" enabled="true" />',
        f'<node resource-id="com.fandazi.app:id/agent_order_action" text="旧确认已失效" enabled="{old_enabled}" />'])+'</hierarchy>'


def test_real_page_semantics_reject_launcher_wrong_state_and_enabled_old_confirmation():
    """命令退出0或节点非空不代表业务页正确；中文、状态及旧确认禁用必须同时满足。"""
    module=api();module.verify_page(page(),resumed=False);module.verify_page(page('暂停'),resumed=True)
    for xml in ('<hierarchy><node text="桌面" /></hierarchy>',page('暂停'),page(old_enabled='true'),page().replace('恢复任务','\ufffd')):
        with pytest.raises(ValueError):module.verify_page(xml,resumed=False)


def add_resume_context(facts):
    """按独立冻结控制协议增加一条pending事件，保留全部旧事件与业务事实。"""
    row=facts['runs'][0];row['context_version']=4;c=row['context_snapshot'];c['version']=4
    body={'phase':'confirmation','status':'paused','source_refs':['source:9'],'control_action':'resume','control_command_id':'resume','conversation_task_id':'task'}
    c['events'].append({'body':body,'kind':'pending','run_id':'run','trace_id':'task-control','turn_seq':2,'event_seq':9,'source_id':'source'})
    c['pending']=[body]


def test_resume_rejects_new_context_business_fact_and_hidden_model_send():
    """合法恢复会推进上下文版本；只能追加控制停点，不能把业务事件或付费调用藏入恢复。"""
    m=api();old=facts();new=copy.deepcopy(old)
    new['tasks'][0].update(lifecycle='active',task_version=6,execution_generation=3)
    new['runs'][0]['snapshot'].update(executionGeneration=3,checkpointVersion=13,taskControlStop={'action':'resume','decision':'apply','commandId':'resume'})
    add_resume_context(new)
    zero={'reserved':0,'enabled':False,'failed':False,'closed':False}
    m.verify_restored(SCOPE,old,new,zero)
    bad=copy.deepcopy(new);bad['runs'][0]['context_snapshot']['entities']=[{'resource_id':'unexpected'}]
    with pytest.raises(ValueError):m.verify_restored(SCOPE,old,bad,zero)
    with pytest.raises(ValueError):m.verify_restored(SCOPE,old,new,{**zero,'reserved':1})
