"""TL-09真实边界补验：重启原字段、既有订单支付重准备，以及动作文字不能串用确认。

只复用正式生产环境夹具；每例新scope，不能把一次已提交写入重发来追求绿灯。
"""
import uuid
from tests.test_task_lifecycle_live import fresh,purchase,assert_business
from tests.task_live_chain_support import message,command,run_state,confirmation,tools
from tests.task_process_driver import SPRING_READINESS_PATH


def test_s04_restart_both_services_preserves_waiting_reason(production_chain):
    """S04：原生两库停点跨Agent/Spring硬重启保留，恢复仅显示字段且工具数不增长。"""
    e=production_chain;case=fresh(e,voucher=True)
    message(e,case,'申请退款，券号'+case['resources']['voucherId'])
    task=e.directory(case)['currentTask'];assert task['stopPoint']['awaitingField']=='reason'
    assert command(e,case,'pause').json()['state']=='committed';before=e.directory(case);executed=tools(e,case)
    # 只停止本驱动拥有且PID/命令/端口一致的进程；MySQL及旧TL-07服务保持。
    e.processes[1].stop();e.processes[0].restart(SPRING_READINESS_PATH)
    e.processes[1].start('/internal/v2/health',e.headers('910000',internal=True))
    assert e.directory(case)==before and tools(e,case)==executed
    assert command(e,case,'resume',task['conversationTaskId']).json()['state']=='committed'
    restored=e.directory(case)['currentTask'];state=run_state(e,case)
    assert restored['conversationTaskId']==task['conversationTaskId'] and restored['stopPoint']['awaitingField']=='reason'
    assert not state['slots'].get('reason') and tools(e,case)==executed
    e.safe('s04.json',dict(task=restored,starts=[p.starts for p in e.processes],tools=executed,business=assert_business(e,case)))


def test_s15_existing_order_payment_requires_new_preparation(production_chain):
    """S15：已建待支付订单切换恢复后只签原订单新确认，订单唯一，明确新确认才支付。"""
    e=production_chain;case=fresh(e);quote=purchase(e,case)
    _,payment=message(e,case,'确认购买',confirmation=confirmation(e,case,quote));old=confirmation(e,case,payment)
    assert_business(e,case,orders=1);task=e.directory(case)['currentTask'];old_state=run_state(e,case)
    old_grant=old_state['prepared']['confirmationGrantId']
    assert command(e,case,'pause').json()['state']=='committed'
    assert command(e,case,'resume',task['conversationTaskId']).json()['state']=='committed'
    _,refused=e.message(case,'确认支付',confirmation=old);assert refused.status_code==409
    assert_business(e,case,orders=1)
    _,prepared=message(e,case,'重新准备原订单的支付');new=confirmation(e,case,prepared)
    state=run_state(e,case);assert state['prepared']['confirmationGrantId']!=old_grant
    assert new['summary']['resourceId']==old['summary']['resourceId'] and new['summary']['action']=='pay_mock_order'
    assert_business(e,case,orders=1)
    request,paid=message(e,case,'确认支付',confirmation=new)
    message(e,case,'确认支付',confirmation=new,request_id=request)
    actual=tools(e,case);assert sum(row['tool_name']=='create_group_buy_order' for row in actual)==1
    assert sum(row['tool_name']=='pay_mock_order' for row in actual)==1
    assert e.sql('SELECT status FROM group_buy_orders WHERE user_id=%s',(case['userId'],))[0]['status']=='PAID'
    e.safe('s15-reprepare.json',dict(order_id=new['summary']['resourceId'],new_grant_distinct=True,tools=actual,business=e.business(case)))


def test_s22_other_action_words_cannot_confirm_current_purchase(production_chain):
    """S22确认隔离：购买摘要配“确认支付”不得执行购买，传对版本/摘要也不替代用户的动作意图。"""
    e=production_chain;case=fresh(e);quote=purchase(e,case);shown=confirmation(e,case,quote)
    _,response=e.message(case,'确认支付',confirmation=shown)
    assert_business(e,case)
    assert not any(row['tool_name']=='create_group_buy_order' for row in tools(e,case)), '支付文字不得串用购买确认'
    assert e.directory(case)['currentTask']['conversationTaskId']==shown['taskId']
    e.safe('s22-wrong-confirmation-action.json',dict(http_status=response.status_code,business=e.business(case),tools=tools(e,case)))
