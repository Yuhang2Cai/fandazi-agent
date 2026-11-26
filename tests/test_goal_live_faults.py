"""GR-08真实目标故障场景：双Agent竞争、四写丢响应、代次围栏和不清库重启。

配置缺失直接失败，不能 skip 后宣称通过。每次运行使用新证据目录和新合成 scope；
首次失败、修复和复验由外层命令分别保存，不选择性拼接样本。
"""
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
import uuid
import httpx
import pytest

from tests.goal_live_support import GoalLiveEnvironment


@pytest.fixture(scope='module')
def goal_live():
    """启动冻结的双Agent、真实Spring、两故障代理和两套MySQL；退出时只关闭本任务进程。"""
    config=os.environ.get('AG04_GOAL_LIVE_CONFIG');attempt=os.environ.get('AG04_GOAL_LIVE_ATTEMPT')
    assert config and attempt,'未配置GR-08真实故障环境，禁止用skip代替验收'
    environment=GoalLiveEnvironment(config,attempt)
    try:yield environment.start()
    finally:environment.close()


def test_gr_s21_same_request_two_agent_processes_have_one_recovery(goal_live):
    """GR-S21：两个独立Agent并发同体均回原回执；异体或同版本新ID冲突且零业务副作用。"""
    e=goal_live;case=e.seed('goal-recovery');request=e.goal_request(case,'gr08-s21-'+str(uuid.uuid4()))
    replies=e.concurrent_recovery(case,request);assert [reply.status_code for reply in replies]==[200,200]
    assert replies[0].json()==replies[1].json() and replies[0].json()['state']=='accepted'
    changed=copy.deepcopy(request);changed['action']='drop_remaining'
    assert e.agent_recovery(case,changed,1).status_code==409
    second=copy.deepcopy(request);second['requestId']='gr08-s21-second-'+str(uuid.uuid4())
    assert e.agent_recovery(case,second,1).status_code==409
    rows=e.sql("SELECT request_id,action,expected_goal_revision,expected_plan_revision,expected_effect_version FROM agent_goal_recoveries "
        "WHERE conversation_task_id=%s AND action<>'revision'",(case['taskId'],))
    assert len(rows)==1 and rows[0]['request_id']==request['requestId']
    assert e.counts(case)==case['baseline']
    e.write_safe('gr-s21-two-agent.json',dict(taskId=case['taskId'],requestId=request['requestId'],
        response_codes=[reply.status_code for reply in replies],recovery_rows=rows,business=e.counts(case),passed=True))


def test_gr_s23_late_recovery_response_after_pause_cannot_write(goal_live):
    """GR-S23：Spring已受理但Agent尚未收到响应时暂停任务，迟到响应不能恢复旧代次或产生后续写。"""
    e=goal_live;case=e.seed('goal-recovery');request=e.goal_request(case,'gr08-s23-'+str(uuid.uuid4()))
    path='/internal/v2/task-admissions/tl08-fixture';gate=e.spring_proxy.arm('POST',path,'after_upstream')
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(e.agent_recovery,case,request,0);assert gate.reached.wait(20),'恢复请求未到达提交后响应边界'
        command,_=e.prepare(case,action='pause');assert e.bridge('process',case,commandId=command['commandId'])['state']=='committed'
        paused=e.bridge('directory',case);gate.release.set();late=future.result(timeout=20)
    assert late.status_code==200 and paused['currentTask'] is None
    assert any(task['conversationTaskId']==case['taskId'] and task['lifecycle']=='paused' for task in paused['pausedTasks'])
    assert e.counts(case)==case['baseline']
    e.write_safe('gr-s23-late-recovery.json',dict(taskId=case['taskId'],commandId=command['commandId'],
        late_status=late.status_code,directory=paused,business=e.counts(case),passed=True))


@pytest.mark.parametrize('tool,domain_table',[
    ('create_group_buy_order','group_buy_orders'),('pay_mock_order','group_buy_orders'),
    ('request_refund','refund_requests'),('submit_complaint','complaint_tickets')])
def test_gr_s09_four_writes_lost_response_use_original_receipt(goal_live,tool,domain_table):
    """GR-S09：四写各自在真实事务提交后丢回包，只查原执行键即可证明一次提交且无第二写键。"""
    e=goal_live;case=e.seed('goal-write:'+tool);before=e.counts(case)
    before_rows=e.sql('SELECT execution_key,tool_name FROM agent_tool_executions WHERE user_id=%s',(case['userId'],))
    gate=e.spring_proxy.arm('POST','/internal/v2/tools/'+tool,'after_upstream',drop=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(e.tool_call,case,True);assert gate.reached.wait(20),tool+' 未到达提交后丢包边界'
        committed=e.counts(case);gate.release.set()
        with pytest.raises(httpx.HTTPError):future.result(timeout=20)
    assert committed['agent_tool_executions']==before['agent_tool_executions']+1
    expected_delta=1 if tool in {'create_group_buy_order','request_refund','submit_complaint'} else 0
    assert committed[domain_table]==before[domain_table]+expected_delta
    if tool=='pay_mock_order':
        status=e.sql('SELECT status FROM group_buy_orders WHERE public_id=%s',(case['orderId'],))[0]['status'];assert status=='PAID'
    receipt=e.receipt(case);assert receipt['state']=='committed' and receipt['toolName']==tool
    after_rows=e.sql('SELECT execution_key,tool_name FROM agent_tool_executions WHERE user_id=%s',(case['userId'],))
    assert len(after_rows)==len(before_rows)+1 and sum(row['execution_key']==case['executionKey'] for row in after_rows)==1
    assert e.counts(case)==committed
    e.write_safe('gr-s09-'+tool+'.json',dict(tool=tool,taskId=case['taskId'],executionKeyHash=receipt['executionKeyHash'],
        before=before,after=committed,receipt=dict(state=receipt['state'],toolName=receipt['toolName'],resources=receipt['resources']),passed=True))


def test_gr_s07_s10_committed_preconditions_stay_one_and_unknown_stays_read_only(goal_live):
    """GR-S07/10：已提交订单和支付键保持不变；未执行退款原键持续unknown且查询不建新准备或写入。"""
    e=goal_live;case=e.seed('goal-write:request_refund');before=e.counts(case)
    committed=list(case['committedExecutionKeys']);assert len(committed)==2
    original_rows=e.sql('SELECT execution_key,tool_name,result_json FROM agent_tool_executions WHERE execution_key IN (%s,%s)',tuple(committed))
    first=e.receipt(case);second=e.receipt(case)
    assert first==second and first['state']=='unknown' and first['resources']=={}
    assert e.counts(case)==before
    after_rows=e.sql('SELECT execution_key,tool_name,result_json FROM agent_tool_executions WHERE execution_key IN (%s,%s)',tuple(committed))
    assert after_rows==original_rows and len(after_rows)==2
    assert not e.sql('SELECT execution_key FROM agent_tool_executions WHERE execution_key=%s',(case['executionKey'],))
    e.write_safe('gr-s07-s10-read-only.json',dict(taskId=case['taskId'],committed_tools=[row['tool_name'] for row in after_rows],
        unknown=dict(state=first['state'],resources=first['resources']),business=before,passed=True))


def test_gr_s24_s25_actual_restart_preserves_goal_budget_versions_outbox_and_receipt(goal_live):
    """GR-S24/25：两端实际重启且不清库，原恢复回执、剩余目标、预算、版本、outbox和业务回执均保持。"""
    e=goal_live;goal_case=e.seed('goal-recovery');recovery=e.goal_request(goal_case,'gr08-restart-'+str(uuid.uuid4()))
    accepted=e.agent_recovery(goal_case,recovery,0);assert accepted.status_code==200
    private=e.prime_private_goal_budget(goal_case);assert private['consumed']=={'goal-read:shared-read:fixed-digest':1}
    write_case=e.seed('goal-write:create_group_buy_order');executed=e.tool_call(write_case,False);assert executed.status_code==200 and executed.json()['ok']
    receipt_before=e.receipt(write_case);snapshot_before=e.scoped_snapshot(goal_case)
    recovery_before=e.bridge('goalRecoveryRead',goal_case,taskId=goal_case['taskId'],requestId=recovery['requestId'])
    private_before=e.private_goal_state(goal_case,private['request'])
    before_pids,after_pids=e.restart_all();assert before_pids!=after_pids
    receipt_after=e.receipt(write_case);snapshot_after=e.scoped_snapshot(goal_case)
    recovery_after=e.bridge('goalRecoveryRead',goal_case,taskId=goal_case['taskId'],requestId=recovery['requestId'])
    private_after=e.private_goal_state(goal_case,private['request'],agent=1)
    assert receipt_after==receipt_before and snapshot_after==snapshot_before
    assert recovery_after==recovery_before and private_after==private_before
    assert private_after['recoveryCounters']=={'goal-read:shared-read:fixed-digest':1}
    outcomes=snapshot_after['projection']['outcomes'];assert any(item['goalId']=='goal-read' and item['status']=='recoverable' for item in outcomes)
    e.write_safe('gr-s24-s25-restart.json',dict(goalTaskId=goal_case['taskId'],writeTaskId=write_case['taskId'],
        before_processes=before_pids,after_processes=after_pids,database_reset=False,versions=snapshot_after['task'],
        remaining=[dict(goalId=item['goalId'],status=item['status']) for item in outcomes],outbox=snapshot_after['outbox'],
        recoveryCounters=private_after['recoveryCounters'],receipt=dict(state=receipt_after['state'],toolName=receipt_after['toolName']),passed=True))
