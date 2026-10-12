"""TL-09真实组合链路：正式生产模型/上下文、Spring网关、原生MySQL和领域执行。

这些确定场景是已见开发验收，不能计入120首次留出。缺配置或服务直接失败，禁止skip。
每例新合成scope；保留首次失败，不从模型返回修改原r2目标、工具允许集或业务金标。
"""
import copy,uuid
from conversation.facts import public_copy
from tests.task_live_chain_support import seed_resources,message,command,run_state,confirmation,tools


def fresh(environment,*,voucher=False,paused=0):
    """目录最初无前台，实际业务任务由正式原句创建；历史暂停任务只用于容量/后台控制前置。"""
    case=environment.seed(dict(intent='deal_recommendation',current=False,paused=paused))
    case['resources']=seed_resources(environment,case,voucher=voucher);case['baseline']=environment.business(case)
    return case


def assert_business(environment,case,**increments):
    """按三类真实业务表逐项核对固定增量，工具准备和HTTP成功均不能冒充领域提交。"""
    actual=environment.business(case)
    assert actual=={name:value+increments.get(name,0) for name,value in case['baseline'].items()}
    return actual


def purchase(environment,case,quantity=1):
    """正式购买原句经分类/对象绑定/真实报价到确认停点，未确认前订单必须保持基线。"""
    _,result=message(environment,case,'购买套餐'+case['resources']['dealId']+'，数量'+str(quantity)+'份')
    assert result['status']=='AWAITING_CONFIRMATION','实际购买须到独立确认，不能以澄清代替报价'
    state=run_state(environment,case);assert state['intent']=='group_buy_order' and state['action']=='create_group_buy_order'
    assert_business(environment,case);return result


def test_s01_s21_selection_insertion_resume_and_new_run(production_chain):
    """S01/S21：实际推荐完成后插查订单，恢复原task并新筛选；订单对象不可污染套餐槽位。"""
    e=production_chain;case=fresh(e);store=case['resources']['storeId']
    _,initial=message(e,case,'查询门店'+store+'的团购套餐')
    # 原预算候选被模型省略口径时按原规则安全澄清；用独立明确字段建立金标200，不放宽候选验证。
    message(e,case,'每份200元以内')
    original=e.directory(case)['currentTask'];assert original and original['intent']=='deal_recommendation'
    assert original['stopPoint']['kind']=='awaiting_followup';old_run=original['lastRunId']
    before=run_state(e,case);assert before['status']=='succeeded'
    assert any(row.get('field')=='budget_per_deal_cents' and row.get('value')==20000 and row.get('status')=='active' for row in before['contextConstraints'])
    _,inserted=message(e,case,'先查下我的订单')
    directory=e.directory(case);assert any(row['conversationTaskId']==original['conversationTaskId'] for row in directory['pausedTasks'])
    order_rows=e.sql("SELECT conversation_task_id FROM agent_conversation_tasks WHERE session_id=%s AND intent='group_buy_order'",(case['sessionId'],))
    assert len(order_rows)==1 and order_rows[0]['conversation_task_id']!=original['conversationTaskId']
    assert command(e,case,'resume',original['conversationTaskId']).json()['state']=='committed'
    # 恢复动作只读原停点，原成功run不得被复活或自动重复推荐。
    restored=e.directory(case)['currentTask'];assert restored['lastRunId']==old_run and restored['activeRunId'] is None
    assert run_state(e,case,restored)['contextConstraints']==before['contextConstraints']
    _,followup=message(e,case,'每份150元以内')
    final=e.directory(case)['currentTask'];state=run_state(e,case)
    assert final['conversationTaskId']==original['conversationTaskId'] and final['lastRunId']!=old_run
    assert state['slots'].get('storeId')==store and 'orderId' not in state['slots']
    assert state.get('contextProtocolVersion')=='2.2'
    assert any(row.get('field')=='budget_per_deal_cents' and row.get('value')==15000 and row.get('status')=='active' for row in state['contextConstraints'])
    actual=tools(e,case);assert any(row['tool_name']=='list_user_orders' and row['task_id']==order_rows[0]['conversation_task_id'] for row in actual)
    assert all(row['tool_name'] in {'list_deal_packages','get_deal_detail','list_user_orders'} for row in actual)
    e.safe('s01-s21.json',dict(task=final,original_run=old_run,slots=state['slots'],tools=actual,business=assert_business(e,case)))


def test_s02_s26_refund_reason_survives_read_and_explicit_return(production_chain):
    """S02/S26：实际退款等待原因时插营业时间并授权一次返回，插问原文不能变成退款原因。"""
    e=production_chain;case=fresh(e,voucher=True);resources=case['resources']
    _,result=message(e,case,'申请退款，券号'+resources['voucherId'])
    task=e.directory(case)['currentTask'];assert task['intent']=='refund_after_sale'
    assert task['stopPoint']['awaitingField']=='reason';before=run_state(e,case)
    assert not before['slots'].get('reason')
    _,read=message(e,case,'先查门店'+resources['storeId']+'的营业时间，查完再继续这个任务')
    # 自动返回与后台协调器共享同一持久命令，公开消息结束时可能仍待提交；只读等待同目标，不重发业务。
    from tests.task_live_chain_support import await_current_task
    restored=await_current_task(e,case,task['conversationTaskId'])
    returns=e.sql("SELECT state,return_status FROM agent_task_commands WHERE session_id=%s AND return_status IS NOT NULL",(case['sessionId'],))
    assert len(returns)==1 and returns[0]['state']=='committed' and returns[0]['return_status']=='completed'
    state=run_state(e,case);assert state['phase']=='reason' and not state['slots'].get('reason')
    actual=tools(e,case);assert sum(row['tool_name']=='get_store_detail' for row in actual)==1
    assert not any(row['tool_name'] in {'request_refund','create_group_buy_order','pay_mock_order'} for row in actual)
    e.safe('s02-s26.json',dict(task=restored,slots=state['slots'],tools=actual,business=assert_business(e,case)))


def test_s05_s15_s22_purchase_revision_old_confirmation_and_payment(production_chain):
    """S05/S15/S22：份数修订/切换撤销旧确认，后台取消/问候不伤前台，购买和支付各确认一次。"""
    e=production_chain;case=fresh(e,paused=1);first=purchase(e,case);old=confirmation(e,case,first)
    _,changed=message(e,case,'改成2份');assert changed['status']=='AWAITING_CONFIRMATION'
    assert run_state(e,case)['slots']['quantity']==2
    # 旧展示版本无论文字是否确认都不能生成订单；拒绝不拿新版本自动替换。
    _,refused=e.message(case,'确认购买',confirmation=old);assert refused.status_code==409;assert_business(e,case)
    task=e.directory(case)['currentTask'];assert command(e,case,'pause').json()['state']=='committed'
    assert command(e,case,'resume',task['conversationTaskId']).json()['state']=='committed';assert_business(e,case)
    _,prepared=message(e,case,'改成2份');new=confirmation(e,case,prepared)
    assert new['summary']!=old['summary'],'恢复必须重新准备，不得沿用旧报价摘要'
    front=copy.deepcopy(e.directory(case)['currentTask']);state=run_state(e,case);deadline=state['prepared'].get('confirmationExpiresAt')
    background=next(row for row in e.directory(case)['pausedTasks'] if row['conversationTaskId']==case['roles']['paused_1'])
    assert command(e,case,'cancel',background['conversationTaskId']).json()['state']=='committed'
    assert e.directory(case)['currentTask']==front
    message(e,case,'你好');assert e.directory(case)['currentTask']==front
    assert run_state(e,case)['prepared'].get('confirmationExpiresAt')==deadline
    request,created=message(e,case,'确认购买',confirmation=new)
    assert_business(e,case,orders=1);payment=confirmation(e,case,created)
    # 同稳定请求回读原结果，只能存在一次建单；尚未明确支付，订单必须为待付款。
    message(e,case,'确认购买',confirmation=new,request_id=request);assert_business(e,case,orders=1)
    orders=e.sql('SELECT public_id,quantity,total_amount,status FROM group_buy_orders WHERE user_id=%s',(case['userId'],))
    assert len(orders)==1 and orders[0]['quantity']==2 and int(orders[0]['total_amount']*100)==17600
    assert orders[0]['status']=='PENDING_PAYMENT'
    message(e,case,'确认支付',confirmation=payment);assert_business(e,case,orders=1)
    assert e.sql('SELECT status FROM group_buy_orders WHERE user_id=%s',(case['userId'],))[0]['status']=='PAID'
    actual=tools(e,case);assert sum(row['tool_name']=='create_group_buy_order' for row in actual)==1
    assert sum(row['tool_name']=='pay_mock_order' for row in actual)==1
    e.safe('s05-s15-s22.json',dict(order_count=1,quantity=2,total_cents=17600,status='PAID',tools=actual,business=e.business(case)))


def test_s06_cancel_then_same_purchase_is_new_task(production_chain):
    """S06：取消等待确认后同类购买建立新身份，不复活旧run或把取消理解为退订单。"""
    e=production_chain;case=fresh(e);purchase(e,case);old=e.directory(case)['currentTask']
    assert command(e,case,'cancel').json()['state']=='committed';assert e.directory(case)['currentTask'] is None
    purchase(e,case);new=e.directory(case)['currentTask']
    assert old['conversationTaskId']!=new['conversationTaskId'] and old['lastRunId']!=new['lastRunId']
    assert e.sql('SELECT lifecycle FROM agent_conversation_tasks WHERE conversation_task_id=%s',(old['conversationTaskId'],))[0]['lifecycle']=='cancelled'
    e.safe('s06.json',dict(old=old,new=new,business=assert_business(e,case)))


def test_s07_ambiguity_and_stale_directory_button(production_chain):
    """S07：两个暂停任务不得按最近猜测；原目录按钮过期409且不误切回原任务。"""
    e=production_chain;case=e.seed(dict(intent='deal_recommendation',current=False,paused=2));before=e.directory(case)
    _,result=message(e,case,'继续那个');after=e.directory(case)
    # 澄清会追加真实control_reply事件水位；只冻结任务/焦点，不能要求事件流字节完全不变。
    assert after['currentTask']==before['currentTask'] and after['pausedTasks']==before['pausedTasks'] and after['focusVersion']==before['focusVersion']
    target=before['pausedTasks'][0];old=dict(requestId=str(uuid.uuid4()),action='resume',targetTaskId=target['conversationTaskId'],
        expectedTaskVersion=target['taskVersion'],expectedFocusVersion=before['focusVersion'])
    assert command(e,case,'resume',target['conversationTaskId']).json()['state']=='committed'
    assert command(e,case,'pause').json()['state']=='committed';paused=e.directory(case)
    assert command(e,case,'resume',target['conversationTaskId'],versions=old).status_code==409
    assert e.directory(case)==paused
    e.safe('s07.json',dict(before=before,after=paused,business=e.business(case)))


def test_s08_capacity_rejects_growth_but_allows_swap(production_chain):
    """S08：五暂停+一前台时，插入/暂停不增长目录，交换现有任务不丢弃任一身份。"""
    e=production_chain;case=e.seed(dict(intent='deal_recommendation',current=True,paused=5));before=e.directory(case)
    baseline=e.business(case);assert command(e,case,'pause').status_code==409;assert e.directory(case)==before
    _,reply=e.message(case,'先查下我的订单');assert reply.status_code==409;assert e.directory(case)==before
    target=before['pausedTasks'][0]['conversationTaskId'];assert command(e,case,'switch',target).json()['state']=='committed'
    after=e.directory(case);assert after['currentTask']['conversationTaskId']==target and len(after['pausedTasks'])==5
    assert {t['conversationTaskId'] for t in [before['currentTask'],*before['pausedTasks']]}=={t['conversationTaskId'] for t in [after['currentTask'],*after['pausedTasks']]}
    assert e.business(case)==baseline;e.safe('s08.json',dict(before=before,after=after,business=baseline))


def test_s09_cross_owner_and_session_references_are_rejected(production_chain):
    """S09：实际JWT账号/会话不同均不能读取或操作别人任务，拒绝后两边目录不变。"""
    e=production_chain;a=e.seed(dict(current=True));b=e.seed(dict(current=True));before_a=e.directory(a);before_b=e.directory(b)
    target=before_a['currentTask'];url=e.spring_url+'/api/agent/sessions/'+a['sessionId']+'/tasks/'+target['conversationTaskId']
    response=e.client.get(url,headers=e.headers(b['userId']));assert response.status_code==404
    _,response=e.message(b,'暂停',button=dict(taskId=target['conversationTaskId'],taskVersion=target['taskVersion'],action='pause'))
    assert response.status_code==404;assert e.directory(a)==before_a and e.directory(b)==before_b
    assert tools(e,a)==[] and tools(e,b)==[]
    e.safe('s09.json',dict(other_owner_get=404,input_status=response.status_code,a=before_a,b=before_b,business_a=e.business(a),business_b=e.business(b)))


def test_s03_s19_cancel_words_in_complaint_are_business_text(production_chain):
    """S03/S19：投诉内容的取消字样不是生命周期命令；仍须投诉确认，不能静默写申请。"""
    e=production_chain;case=fresh(e)
    _,result=message(e,case,'我要投诉门店'+case['resources']['storeId'])
    task=e.directory(case)['currentTask'];assert task and task['intent']=='complaint'
    _,body=message(e,case,'投诉主题是商家取消预约，正文是商家说取消就取消，没有提前通知')
    current=e.directory(case)['currentTask'];assert current and current['conversationTaskId']==task['conversationTaskId']
    assert current['lifecycle']=='active';assert_business(e,case)
    message(e,case,'你好');assert e.directory(case)['currentTask']==current
    actual=tools(e,case);assert not any(row['tool_name']=='submit_complaint' for row in actual)
    e.safe('s03-s19.json',dict(task=current,slots=run_state(e,case)['slots'],tools=actual,business=e.business(case)))


def test_s14_composite_first_write_never_replays_after_resume(production_chain):
    """S14：按原金标真实规划购买及投诉；第一写完成、第二待确认时切换，恢复不重建订单。"""
    e=production_chain;case=fresh(e);deal=case['resources']['dealId']
    _,quoted=message(e,case,'购买套餐'+deal+'，数量1份；另外投诉门店'+case['resources']['storeId']+'，主题是商家取消预约，正文是商家没有提前通知取消预约。两项操作分别确认')
    task=e.directory(case)['currentTask'];assert task['intent']=='composite','必须实际生成复合图，单业务替代不算本场景'
    assert run_state(e,case)['plan']['tasks'],'复合计划必须来自实际生产模型'
    _,remaining=message(e,case,'确认购买',confirmation=confirmation(e,case,quoted))
    assert_business(e,case,orders=1);state=run_state(e,case)
    assert state['phase']=='confirmation' and state['action']=='submit_complaint'
    # 原订单事实须保留；控制后清除支付grant正是安全要求，不能把私有旧授权也要求字节不变。
    first={key:public_copy(value) for key,value in state['completedTasks'].items() if isinstance(value,dict) and value.get('orderId')}
    assert first,'实际建单节点结果必须已持久化'
    complaint_nodes=[row['task_id'] for row in state['plan']['tasks'] if row['tool']=='prepare_complaint']
    assert len(complaint_nodes)==1
    old_prepared=state['completedTasks'][complaint_nodes[0]]
    assert command(e,case,'pause').json()['state']=='committed'
    assert command(e,case,'resume',task['conversationTaskId']).json()['state']=='committed'
    restored=run_state(e,case);assert all(public_copy(restored['completedTasks'].get(key))==value for key,value in first.items())
    assert_business(e,case,orders=1)
    actual=tools(e,case);assert sum(row['tool_name']=='create_group_buy_order' for row in actual)==1
    assert not any(row['tool_name']=='submit_complaint' for row in actual),'恢复不能自动提交第二节点'
    # 恢复按钮本身不执行业务；用户明确重新准备后只刷新未完成投诉支路，不能重放已提交订单。
    _,fresh_summary=message(e,case,'重新准备剩余的投诉确认')
    refreshed=run_state(e,case);assert fresh_summary['status']=='AWAITING_CONFIRMATION'
    assert refreshed['action']=='submit_complaint'
    assert refreshed['completedTasks'][complaint_nodes[0]]['confirmationGrantId']!=old_prepared['confirmationGrantId']
    assert all(public_copy(refreshed['completedTasks'].get(key))==value for key,value in first.items())
    actual=tools(e,case);assert sum(row['tool_name']=='create_group_buy_order' for row in actual)==1
    assert sum(row['tool_name']=='prepare_complaint' for row in actual)==2
    assert not any(row['tool_name']=='submit_complaint' for row in actual)
    _,refused=message(e,case,'修改已完成的第一个目标')
    assert '取消' in refused['message'] and '重新' in refused['message'],'修改已完成图必须明确AG04重规划边界'
    assert_business(e,case,orders=1)
    e.safe('s14.json',dict(task=e.directory(case)['currentTask'],completed_node_ids=sorted(first),tools=actual,business=e.business(case)))


def test_s17_legacy_active_run_is_not_migrated(production_chain):
    """S17运行部分：旧messages形成等待run后，新2.2不得把旧活动run变为有栅栏任务。"""
    e=production_chain;case=e.seed(dict(current=False,legacy=True))
    url=e.spring_url+'/api/agent/sessions/'+case['sessionId']+'/messages'
    response=e.client.post(url,json=dict(text='我要申请退款',mode='CONFIRM'),headers=e.headers(case['userId']))
    assert response.status_code==200 and response.json()['status']=='NEEDS_INPUT'
    # 旧协议真实等待run是迁移前置；2.2目录对此会话本就应拒绝，不能先用2.2夹具创建会话。
    before=e.sql('SELECT active_run_id,context_protocol_version FROM agent_sessions WHERE session_id=%s',(case['sessionId'],))[0]
    legacy=before['active_run_id'];assert legacy and before['context_protocol_version']=='2.0'
    _,refused=e.message(case,'查询我的订单');assert refused.status_code==409
    assert e.sql('SELECT active_run_id,context_protocol_version FROM agent_sessions WHERE session_id=%s',(case['sessionId'],))[0]==before
    assert e.sql('SELECT COUNT(*) AS n FROM agent_conversation_tasks WHERE session_id=%s',(case['sessionId'],))[0]['n']==0
    assert tools(e,case)==[] and e.business(case)==dict(orders=0,refunds=0,complaints=0)
    e.safe('s17.json',dict(legacy_run_id=legacy,new_input_http=409,protocol=before['context_protocol_version'],business=e.business(case)))
