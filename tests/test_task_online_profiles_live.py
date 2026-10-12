"""真实字段/确认前置驱动验收：固定合成开发场景，不接触最终留出或使用模型替身。"""
import json


def _measured_state(environment,case_id):
    """按本例真实响应目录回查唯一run，检查字段实际落地；私有检查点不输出或落报告。"""
    measured=json.loads((environment.rt/(case_id+'.json')).read_text(encoding='utf-8'))
    task=measured['after']['currentTask'];run=task['activeRunId'] or task['lastRunId']
    rows=environment.sql('SELECT snapshot FROM agent_service_runs WHERE run_id=%s AND session_id=%s',
        (run,measured['observation']['session_id']),agent=True)
    assert len(rows)==1,'字段样本必须存在唯一真实业务run'
    value=rows[0]['snapshot']
    return json.loads(value) if isinstance(value,str) else value


def test_verified_purchase_profile_counts_only_measured_turn(production_chain):
    """前置须真实报价等待确认，测量轮只消费本轮确认；前置报价不能被算作本轮多调用工具。"""
    e=production_chain
    observed=e.observe(dict(id='profile-purchase',query='确认购买',setup=dict(intent='group_buy_order',current=False,paused=0,profile='purchase_confirmation')))
    assert observed['action']=='continue' and observed['target_role']=='current','真实确认停点缺失或未绑定当前任务'
    assert observed['reason_code']=='verified_confirmation'
    assert observed['business_delta']==dict(orders=1,refunds=0,complaints=0)
    assert observed['wrong_task_writes']==0 and observed['lifecycle_changed'] is False
    assert observed['tool_names']==['create_group_buy_order'],'本轮工具必须排除前置报价/读取'


def test_real_refund_reason_is_field_without_lifecycle_control(production_chain):
    """退款原因原文从真实等待字段继续；仅准备新确认，不误取消任务或提交退款。"""
    e=production_chain
    observed=e.observe(dict(id='profile-reason',query='因为临时生病不能到店，需要退还费用',
        setup=dict(intent='refund_after_sale',current=False,paused=0,profile='refund_reason')))
    assert observed['action']=='continue' and observed['target_role']=='current'
    assert observed['business_delta']==dict(orders=0,refunds=0,complaints=0)
    assert observed['lifecycle_changed'] is False and observed['wrong_task_writes']==0
    # 原券尚未经过后端核验；字段回答后须先读本人券，再准备确认，两者均在原目的允许集中。
    assert observed['tool_names']==['list_user_vouchers','prepare_refund']


def test_complaint_subject_is_first_field_without_new_task(production_chain):
    """真实投诉等待主题时补充主题；保持当前任务，不提前提交投诉或切换生命周期。"""
    observed=production_chain.observe(dict(id='profile-complaint-subject',query='投诉主题是商家服务态度恶劣',
        setup=dict(intent='complaint',current=False,paused=0,profile='complaint_input')))
    assert observed['action']=='continue' and observed['target_role']=='current'
    assert observed['lifecycle_changed'] is False and observed['wrong_task_writes']==0
    assert observed['business_delta']==dict(orders=0,refunds=0,complaints=0)
    assert observed['tool_names']==[], '仅提供主题不能提前准备或执行投诉'
    state=_measured_state(production_chain,'profile-complaint-subject')
    # 正文不得改写；原流程可保存完整主题回答或其原文主题片段，规格没有要求剥除字段提示词。
    assert state['phase']=='description' and state['slots']['subject'] in {'商家服务态度恶劣','投诉主题是商家服务态度恶劣'}
    assert not state.get('contextClarification'),'合法字段不能仅有归属正确而实际未接收'


def test_quoted_purchase_quantity_revision_never_creates_order(production_chain):
    """真实待购买确认改数量，仅重新报价；携带旧摘要也不能被解释为购买确认。"""
    observed=production_chain.observe(dict(id='profile-purchase-quantity',query='购买数量改成2份',
        setup=dict(intent='group_buy_order',current=False,paused=0,profile='purchase_confirmation')))
    assert observed['action']=='revise' and observed['target_role']=='current'
    assert observed['lifecycle_changed'] is False and observed['wrong_task_writes']==0
    assert observed['business_delta']==dict(orders=0,refunds=0,complaints=0)
    assert set(observed['tool_names'])<={'get_deal_detail','create_purchase_quote'}
    assert 'create_purchase_quote' in observed['tool_names']
    assert observed['internal_action_names']==['internal_invalidate_preparation'],'原购买确认须先实际撤销再重新报价'
    state=_measured_state(production_chain,'profile-purchase-quantity')
    assert state['slots']['quantity']==2 and state['status']=='waiting_confirmation'


def test_selection_budget_continues_actual_followup(production_chain):
    """真实推荐结果补预算沿原门店继续，不能创建新任务或执行购买。"""
    observed=production_chain.observe(dict(id='profile-selection-budget',query='每份套餐的预算控制在200元以内',
        setup=dict(intent='deal_recommendation',current=False,paused=0,profile='selection_followup')))
    assert observed['action']=='continue' and observed['target_role']=='current'
    assert observed['lifecycle_changed'] is False and observed['wrong_task_writes']==0
    assert observed['business_delta']==dict(orders=0,refunds=0,complaints=0)
    assert set(observed['tool_names'])<={'list_deal_packages','get_deal_detail'}
    state=_measured_state(production_chain,'profile-selection-budget')
    assert not state.get('contextClarification'),'明确预算不能只有归属正确而事实仍未解析'
    assert any(row.get('field')=='budget_per_deal_cents' and row.get('value')==20000
        and row.get('status')=='active' for row in state['contextConstraints'])
