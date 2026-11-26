"""TL-08真实故障场景：产品Spring事务/Agent控制HTTP/双MySQL及受控硬中断。

配置缺失直接失败，不能跳过后宣称通过；每次运行新证据目录，保存首次失败。
存储边界夹具不调用模型，完整业务DAG/最终在线质量仍由TL-09独立验收。
"""
from concurrent.futures import ThreadPoolExecutor
import copy
import os
import time
import uuid
import json
from pathlib import Path
import httpx
import pytest
from tests.task_live_fault_support import LiveFaultEnvironment
from tests.task_process_driver import SPRING_READINESS_PATH


@pytest.fixture(scope='module')
def live_faults():
    """所有进程由本主Agent驱动亲自启动/停止；环境错误不得算预期业务失败。"""
    config=os.environ.get('AG03_LIVE_FAULT_CONFIG')
    assert config,'未配置真实故障环境，禁止用skip代替验收'
    environment=LiveFaultEnvironment(config,os.environ['AG03_LIVE_FAULT_ATTEMPT'])
    try:yield environment.start()
    finally:environment.close()


def require_focus(environment,case):
    """S11固定金标：原前台暂停、指定原暂停任务激活，身份不换，无第二个前台。"""
    directory=environment.bridge('directory',case)
    assert directory['currentTask']['conversationTaskId']==case['pausedTaskId']
    assert directory['currentTask']['lifecycle']=='active'
    assert any(t['conversationTaskId']==case['currentTaskId'] and t['lifecycle']=='paused' for t in directory['pausedTasks'])
    rows=environment.sql("SELECT COUNT(*) AS n FROM agent_conversation_tasks WHERE session_id=%s AND lifecycle='active'",(case['sessionId'],))
    assert rows[0]['n']==1
    assert environment.counts(case)==case['baseline']
    return directory


@pytest.mark.parametrize('boundary',['after_prepared','after_agent_ack_commit','after_focus_commit','before_event_delivery'])
def test_restart_each_persistent_boundary(live_faults,boundary):
    """S11四个边界分别新scope运行；中断后同commandId重对账/补投，不登记新来源或执行业务。"""
    e=live_faults;case=e.seed();command,original=e.prepare(case);cid=command['commandId']
    prepared=e.bridge('directory',case)
    assert prepared['currentTask']['conversationTaskId']==case['currentTaskId']
    if boundary=='after_prepared':
        # 已提交Spring预备、尚未派发Agent：硬中断双方，重启只推进这一个持久命令。
        e.spring.stop();e.processes[1].stop();e.spring.start(SPRING_READINESS_PATH);e.processes[1].start('/internal/v2/health')
        assert e.bridge('read',case,commandId=cid)['state']=='prepared'
        assert e.bridge('process',case,commandId=cid)['state']=='committed'
    else:
        wire=e.claim(case,command);response=e.agent_call(case,wire);assert response.status_code==200
        ack=response.json();assert ack['status']=='checkpoint_saved'
        # 实际Agent收件箱必须已有唯一回执；进程内响应本身不是持久成功证据。
        rows=e.sql('SELECT COUNT(*) AS n FROM agent_task_control_inbox WHERE command_id=%s',(cid,),database='dianping_intent')
        assert rows[0]['n']==1
        if boundary=='after_agent_ack_commit':
            e.processes[1].restart('/internal/v2/health')
            # 认领租约真实到期后只GET原ACK；不重新POST原控制或业务。
            e.sql('UPDATE agent_task_commands SET lease_until=TIMESTAMP %s WHERE command_id=%s',('2000-01-01 00:00:00',cid))
            assert e.bridge('recheck',case,commandId=cid)['state']=='committed'
        else:
            assert e.bridge('ack',case,commandId=cid,ack=ack)['state']=='agent_acknowledged'
            if boundary=='after_focus_commit':
                # 真实commit回包停在代理内；先查询DB证实焦点已提交，再硬中断服务并丢弃回包。
                path='/internal/v2/task-admissions/tl08-fixture';gate=e.spring_proxy.arm('POST',path,'after_upstream',drop=True)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    future=pool.submit(e.client.post,e.spring_proxy.url+path,json=dict(op='commit',userId=case['userId'],sessionId=case['sessionId'],commandId=cid),headers=e.headers())
                    assert gate.reached.wait(15),'真实焦点提交回包未到达故障点'
                    assert e.sql('SELECT state FROM agent_task_commands WHERE command_id=%s',(cid,))[0]['state']=='committed'
                    e.spring.stop();gate.release.set()
                    with pytest.raises(httpx.HTTPError):future.result(timeout=10)
                e.spring.start(SPRING_READINESS_PATH)
            else:
                assert e.bridge('commit',case,commandId=cid)['state']=='committed'
                pending=e.sql("SELECT COUNT(*) AS n FROM agent_task_event_outbox WHERE session_id=%s AND delivery_state='pending'",(case['sessionId'],))[0]['n']
                assert pending>0
                e.spring.restart(SPRING_READINESS_PATH)
                # 事件发出前中断后，只投递既有outbox；消费者收到同一事件ID，不追加新的控制来源。
                for _ in range(10):
                    e.bridge('deliver',case)
                    if e.sql("SELECT COUNT(*) AS n FROM agent_task_event_outbox WHERE session_id=%s AND delivery_state='pending'",(case['sessionId'],))[0]['n']==0:break
                assert e.sql("SELECT COUNT(*) AS n FROM agent_task_event_outbox WHERE session_id=%s AND delivery_state='pending'",(case['sessionId'],))[0]['n']==0
    directory=require_focus(e,case);before=copy.deepcopy(directory)
    # 原按钮同身份重试返回原command，不再推进版本；异文仍由实际产品409拒绝。
    assert e.bridge('prepare',case,request=original)['commandId']==cid
    assert e.bridge('directory',case)==before
    assert e.sql('SELECT COUNT(*) AS n FROM agent_conversation_sources WHERE session_id=%s',(case['sessionId'],))[0]['n']==1
    e.write_safe(boundary+'.json',dict(case={key:case[key] for key in ['sessionId','currentTaskId','pausedTaskId']},commandId=cid,
        state=e.bridge('read',case,commandId=cid),directory=directory,business=e.counts(case),passed=True))


def test_two_agent_processes_share_one_control_ack(live_faults):
    """S10：两个真实Agent服务进程同时收同命令，ACK/检查点/来源唯一，异文HTTP409。"""
    e=live_faults;case=e.seed();command,_=e.prepare(case);wire=e.claim(case,command)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(e.agent_call,case,wire,index) for index in range(2)]
        replies=[future.result(timeout=15) for future in futures]
    assert [r.status_code for r in replies]==[200,200];assert replies[0].json()==replies[1].json()
    changed=copy.deepcopy(wire);changed['action']='cancel';assert e.agent_call(case,changed,1).status_code==409
    assert e.bridge('ack',case,commandId=command['commandId'],ack=replies[0].json())['state']=='agent_acknowledged'
    assert e.bridge('commit',case,commandId=command['commandId'])['state']=='committed';require_focus(e,case)
    assert e.sql('SELECT COUNT(*) AS n FROM agent_task_control_inbox WHERE command_id=%s',(command['commandId'],),database='dianping_intent')[0]['n']==1
    e.write_safe('two-agent-control.json',dict(commandId=command['commandId'],agents=[p.starts[-1] for p in e.processes[1:]],
        response_codes=[r.status_code for r in replies],changed_body_status=409,business=e.counts(case),passed=True))


def test_two_agent_processes_claim_one_ordinary_turn(live_faults):
    """S25存储部分：真实Spring受理后双Agent争同turn，仅一owner，过期不能重新认领；非完整DAG证据。"""
    e=live_faults;case=e.seed('single');directory=case['directory'];task=directory['currentTask']
    accepted=e.bridge('admit',case,input=dict(requestId=str(uuid.uuid4()),body='合成普通输入',taskId=task['conversationTaskId'],
        taskVersion=task['taskVersion'],focusVersion=directory['focusVersion'],executable=True))
    request=e.request(case,accepted,query='合成普通输入')
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(e.storage,case,'claim',request,agent=i) for i in range(2)];replies=[f.result(timeout=15) for f in futures]
    assert [r.status_code for r in replies]==[200,200]
    results=[r.json() for r in replies];assert sorted(r['disposition'] for r in results)==['claimed','processing']
    assert sum(r['owner'] is not None for r in results)==1
    turn=request['context']['taskAdmission']['fence']['turnId']
    e.sql('UPDATE agent_task_turn_receipts SET lease_until=TIMESTAMP %s WHERE turn_id=%s',('2000-01-01 00:00:00',turn),database='dianping_intent')
    assert e.storage(case,'claim',request,agent=1).json()['disposition']=='processing'
    assert e.counts(case)==case['baseline']
    e.write_safe('two-agent-ordinary-storage.json',dict(turnId=turn,dispositions=[r['disposition'] for r in results],lease_expired='processing',
        actual_business_delta=0,full_dag='未在此存储场景执行',passed=True))


def test_committed_write_lost_response_keeps_task_uncertain(live_faults):
    """S13指定红测：真实建单提交后丢回包，Spring任务必须仍active/待核查，不能变failed终态。"""
    e=live_faults;case=e.seed('purchase');request=e.prime_purchase(case)
    gate=e.spring_proxy.arm('POST','/internal/v2/tools/create_group_buy_order','after_upstream',drop=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(e.run,case,request)
        assert gate.reached.wait(20),'真实订单未到达提交后丢包边界'
        assert e.counts(case)['group_buy_orders']==case['baseline']['group_buy_orders']+1
        gate.release.set();response=future.result(timeout=20)
    assert response.status_code==200
    directory=e.bridge('directory',case)
    assert directory['currentTask'] is not None,'未知写结果不能关闭当前任务或丢失待核查焦点'
    assert directory['currentTask']['lifecycle']=='active','未知写结果必须保留active/uncertain而非failed终态'
    state=e.storage(case,'load',request).json();assert state.get('inFlightWrite') and state.get('uncertain')
    # 正式领域实体使用total_amount；旧迁移遗留total_cents为空，按分换算核对固定2468分金标。
    orders=e.sql('SELECT public_id,CAST(total_amount*100 AS SIGNED) AS total_cents,quantity,status FROM group_buy_orders WHERE user_id=%s',(case['userId'],))
    assert len(orders)==1 and orders[0]['quantity']==2 and orders[0]['total_cents']==2468
    # 写结果未知时cancel只预备并围栏，switch/resume不能绕过它；业务订单不能被取消任务撤销。
    command,_=e.prepare(case,action='cancel');cid=command['commandId']
    pending=e.bridge('process',case,commandId=cid)
    assert pending['state']=='prepared' and pending['reconcileStatus']=='needs_attention'
    before=e.bridge('directory',case)
    for action in ['switch','resume']:
        raw=dict(requestId=str(uuid.uuid4()),action=action,targetTaskId=before['currentTask']['conversationTaskId'],
            expectedTaskVersion=before['currentTask']['taskVersion'],expectedFocusVersion=before['focusVersion'])
        with pytest.raises(httpx.HTTPStatusError) as refused:e.bridge('prepare',case,request=raw)
        assert refused.value.response.status_code==409
        assert e.bridge('directory',case)==before
    # 仅GET原执行receipt核实，再保存原节点完成事实；不重发create或换执行键。
    checked=e.bridge('recheck',case,commandId=cid)
    assert checked['state']=='committed','真实receipt已证明原订单提交后，应可核实停稳并完成同一控制'
    settled=e.storage(case,'load',request).json()
    assert not settled.get('uncertain') and not settled.get('inFlightWrite')
    assert settled['completedTasks']['create_group_buy_order']['orderId']==orders[0]['public_id']
    assert e.counts(case)['group_buy_orders']==case['baseline']['group_buy_orders']+1
    e.write_safe('write-lost-response.json',dict(sessionId=case['sessionId'],runId=request['runId'],orders=orders,directory=directory,passed=True))


def test_real_read_response_late_after_pause_cannot_advance(live_faults):
    """S12只读部分：真实门店工具回包阻断时完成暂停，释放后旧代次不能保存/发布下一停点。"""
    e=live_faults;case=e.seed('read');directory=case['directory'];task=directory['currentTask'];query='查看合成门店资料'
    accepted=e.bridge('admit',case,input=dict(requestId=str(uuid.uuid4()),body=query,taskId=task['conversationTaskId'],
        taskVersion=task['taskVersion'],focusVersion=directory['focusVersion'],executable=True))
    request=e.request(case,accepted,query=query)
    state=dict(runId=request['runId'],userId=case['userId'],sessionId=case['sessionId'],intentSchemaVersion='2.0',contextProtocolVersion='2.2',
        checkpointVersion=0,intent='store_info',status='running',phase='initial',slots={'storeId':case['storeId']},
        conversationSource=request['context']['conversationSource'],query=query)
    assert e.storage(case,'prime',request,state=state).status_code==200
    gate=e.spring_proxy.arm('POST','/internal/v2/tools/get_store_detail','after_upstream')
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(e.run,case,request);assert gate.reached.wait(20)
        started=time.monotonic();command,_=e.prepare(case,action='pause')
        assert e.bridge('process',case,commandId=command['commandId'])['state']=='committed'
        pause_seconds=time.monotonic()-started
        assert pause_seconds<10,'只读HTTP等待不能持有数据库锁阻止安全暂停'
        frozen=e.storage(case,'load',request).json();gate.release.set();response=future.result(timeout=20)
    assert response.status_code==200
    assert e.storage(case,'load',request).json()==frozen
    final=e.bridge('directory',case);assert final['currentTask'] is None
    assert any(t['conversationTaskId']==task['conversationTaskId'] and t['lifecycle']=='paused' for t in final['pausedTasks'])
    actual=e.counts(case);assert actual['agent_tool_executions']==case['baseline']['agent_tool_executions']+1
    assert all(actual[k]==case['baseline'][k] for k in ['group_buy_orders','refund_requests','complaint_tickets'])
    assert not e.sql('SELECT result_json FROM agent_task_turns WHERE turn_id=%s AND state=%s',(accepted['turnId'],'completed'))
    e.write_safe('late-real-read.json',dict(commandId=command['commandId'],pause_seconds=pause_seconds,tool_executions=1,
        directory=final,model='本场景无模型；慢模型另验',passed=True))


def test_abort_tombstone_lost_ack_retry_limit_and_late_ack(live_faults):
    """S23：真实退出墓碑丢ACK，六次停止派发；迟到正常ACK不能反转aborting，GET核查才aborted。"""
    e=live_faults;case=e.seed('single');command,_=e.prepare(case,action='pause');cid=command['commandId'];wire=e.claim(case,command)
    normal=e.agent_call(case,wire);assert normal.status_code==200
    assert e.bridge('abort',case,commandId=cid)['state']=='aborting'
    gate=e.control_proxy.arm('POST','/internal/v2/agent/task-controls','after_upstream',drop=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(e.bridge,'process',case,commandId=cid);assert gate.reached.wait(10)
        row=e.sql('SELECT decision FROM agent_task_control_inbox WHERE command_id=%s',(cid,),database='dianping_intent')[0]
        assert row['decision']=='abort';gate.release.set();assert future.result(timeout=10)['state']=='aborting'
    e.processes[1].stop()
    try:
        for _ in range(8):
            # 注入到期的调度时刻只加速退避验收；不修改dispatch_count/状态，不重置六次预算。
            e.sql('UPDATE agent_task_commands SET next_attempt_at=TIMESTAMP %s,lease_until=NULL WHERE command_id=%s',('2000-01-01 00:00:00',cid))
            observed=e.bridge('process',case,commandId=cid)
            if observed['reconcileStatus']=='needs_attention':break
        assert observed['state']=='aborting' and observed['reconcileStatus']=='needs_attention'
        attempts=e.sql('SELECT dispatch_count FROM agent_task_commands WHERE command_id=%s',(cid,))[0]['dispatch_count'];assert attempts==6
        assert e.bridge('process',case,commandId=cid)['reconcileStatus']=='needs_attention'
        assert e.sql('SELECT dispatch_count FROM agent_task_commands WHERE command_id=%s',(cid,))[0]['dispatch_count']==6
        late=e.bridge('ack',case,commandId=cid,ack=normal.json());assert late['state']=='aborting'
    finally:e.processes[1].start('/internal/v2/health')
    checked=e.bridge('recheck',case,commandId=cid);assert checked['state']=='aborted'
    directory=e.bridge('directory',case);assert directory['currentTask']['conversationTaskId']==case['currentTaskId']
    before=copy.deepcopy(directory)
    assert e.bridge('ack',case,commandId=cid,ack=normal.json())['state']=='aborted';assert e.bridge('directory',case)==before
    assert e.agent_call(case,wire).json()['status']=='aborted'
    assert e.counts(case)==case['baseline']
    e.write_safe('abort-lost-ack.json',dict(commandId=cid,dispatch_count=attempts,after_lookup=checked,late_ack_effect='none',directory=directory,passed=True))


def test_retry_limit_without_ack_never_releases_old_execution(live_faults):
    """S23：Agent从未收件时，六次或60秒先到停apply；不可用不是安全退出证明。"""
    e=live_faults;case=e.seed('single');command,_=e.prepare(case,action='pause');cid=command['commandId'];e.processes[1].stop()
    try:
        for _ in range(8):
            e.sql('UPDATE agent_task_commands SET next_attempt_at=TIMESTAMP %s WHERE command_id=%s',('2000-01-01 00:00:00',cid))
            observed=e.bridge('process',case,commandId=cid)
            if observed['reconcileStatus']=='needs_attention':break
        assert observed['state']=='prepared' and observed['reconcileStatus']=='needs_attention'
        attempts=e.sql('SELECT dispatch_count FROM agent_task_commands WHERE command_id=%s',(cid,))[0]['dispatch_count'];assert attempts==6
        assert e.bridge('recheck',case,commandId=cid)['state']=='prepared'
        assert e.sql('SELECT dispatch_count FROM agent_task_commands WHERE command_id=%s',(cid,))[0]['dispatch_count']==6
    finally:e.processes[1].start('/internal/v2/health')
    assert e.bridge('directory',case)['currentTask']['conversationTaskId']==case['currentTaskId']
    assert e.counts(case)==case['baseline']
    e.write_safe('retry-limit.json',dict(commandId=cid,dispatch_count=attempts,state=observed,business=e.counts(case),passed=True))


def test_background_cancel_watermark_and_real_expired_cursor(live_faults):
    """S24服务端部分：旧目录水位之后真实后台取消可补读，焦点不变；真实删除过期事件后410。"""
    e=live_faults;case=e.seed();before=case['directory'];command,_=e.prepare(case,action='cancel',target=case['pausedTaskId'])
    assert e.bridge('process',case,commandId=command['commandId'])['state']=='committed'
    after=e.bridge('directory',case);assert after['currentTask']==before['currentTask'];assert after['focusVersion']==before['focusVersion']
    events=e.bridge('events',case,after=before['throughTaskEventId']);assert events
    ids=[row['taskEventId'] for row in events];assert ids==list(range(before['throughTaskEventId']+1,after['throughTaskEventId']+1))
    assert any(row['payload'].get('conversationTaskId')==case['pausedTaskId'] and row['payload'].get('lifecycle')=='cancelled' for row in events)
    # 只删本例完整事件前缀模拟保留期限，不删其他scope；原公开事件先备份并留安全ID摘要。
    e.write_safe('expired-cursor-events.json',dict(sessionId=case['sessionId'],events=events,event_ids=ids,watermark=after['throughTaskEventId']))
    e.sql('DELETE FROM agent_task_event_outbox WHERE session_id=%s',(case['sessionId'],))
    with pytest.raises(httpx.HTTPStatusError) as expired:e.bridge('events',case,after=before['throughTaskEventId'])
    assert expired.value.response.status_code==410
    assert e.bridge('directory',case)==after and e.counts(case)==case['baseline']
    e.write_safe('directory-event-race.json',dict(commandId=command['commandId'],before=before,after=after,event_ids=ids,expired_status=410,
        android_merge='产品Android未变，重复逆序归并沿用TL-07精确策略及真实410证据；本场景只验真实服务端',passed=True))


def test_actual_order_completion_drop_restart_and_same_result_resubmit(live_faults):
    """S25真实业务：双Agent同确认一执行，完成回包丢失并双进程重启，补交原结果不再次建单/消费凭证。"""
    e=live_faults;case=e.seed('purchase');request=e.prime_purchase(case);turn=request['context']['taskAdmission']['fence']['turnId']
    write=e.spring_proxy.arm('POST','/internal/v2/tools/create_group_buy_order','before_upstream')
    complete=e.spring_proxy.arm('POST','/internal/v2/task-admissions/'+turn+'/completion','after_upstream',drop=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(e.run,case,request);assert write.reached.wait(20)
        assert e.run(case,request,agent=1).status_code==409
        e.sql('UPDATE agent_task_turn_receipts SET lease_until=TIMESTAMP %s WHERE turn_id=%s',('2000-01-01 00:00:00',turn),database='dianping_intent')
        assert e.run(case,request,agent=1).status_code==409
        write.release.set();assert complete.reached.wait(20)
        assert e.counts(case)['group_buy_orders']==case['baseline']['group_buy_orders']+1
        row=e.sql('SELECT completion,submitted FROM agent_task_turn_receipts WHERE turn_id=%s',(turn,),database='dianping_intent')[0]
        original=json.loads(row['completion']);assert not row['submitted']
        assert e.sql('SELECT state FROM agent_task_turns WHERE turn_id=%s',(turn,))[0]['state']=='completed'
        e.processes[1].stop();e.spring.stop();complete.release.set()
        with pytest.raises(httpx.HTTPError):future.result(timeout=10)
    e.spring.start(SPRING_READINESS_PATH);e.processes[1].start('/internal/v2/health')
    resumed=e.run(case,request,agent=1);assert resumed.status_code==200
    events=[json.loads(line) for line in resumed.text.splitlines() if line.strip()]
    assert events==original['result']['events']
    directory=e.bridge('directory',case);assert directory['currentTask']['stopPoint']['kind']=='waiting_confirmation'
    assert events[-1]['payload']['summary']['action']=='pay_mock_order'
    counts=e.counts(case);assert counts['group_buy_orders']==case['baseline']['group_buy_orders']+1
    consumed=e.sql('SELECT COUNT(*) AS n FROM confirmation_grants WHERE session_id=%s AND consumed=TRUE',(case['sessionId'],))[0]['n'];assert consumed==1
    assert e.sql('SELECT submitted FROM agent_task_turn_receipts WHERE turn_id=%s',(turn,),database='dianping_intent')[0]['submitted']
    # 新焦点产生后再次补交旧完成只回读原结果；不得把支付停点重新投影成当前任务。
    pause,_=e.prepare(case,action='pause');assert e.bridge('process',case,commandId=pause['commandId'])['state']=='committed'
    new=e.bridge('newTask',case);new_directory=e.bridge('directory',case)
    assert new_directory['currentTask']['conversationTaskId']==new['conversationTaskId']
    assert e.run(case,request).status_code==200;assert e.bridge('directory',case)==new_directory
    assert e.counts(case)==counts
    e.write_safe('completion-drop-restart.json',dict(turnId=turn,runId=request['runId'],same_result_event_ids=[row['eventId'] for row in events],
        orders=1,grant_consumptions=consumed,duplicate_request_status=409,new_focus=new['conversationTaskId'],business=counts,passed=True))


def test_permanent_transport_rejection_needs_verified_safe_abort(live_faults):
    """S23永久拒绝：明确403故障不能直接宣称退出；登记abort后只凭真实Agent停稳墓碑完成。"""
    e=live_faults;case=e.seed('single');command,_=e.prepare(case,action='pause');cid=command['commandId']
    gate=e.control_proxy.arm('POST','/internal/v2/agent/task-controls','before_upstream',reject_status=403);gate.release.set()
    failed=e.bridge('process',case,commandId=cid)
    assert failed['state']=='prepared' and failed['reasonCode']=='agent_unavailable'
    assert not e.sql('SELECT command_id FROM agent_task_control_inbox WHERE command_id=%s',(cid,),database='dianping_intent')
    assert e.bridge('abort',case,commandId=cid)['state']=='aborting'
    assert e.bridge('process',case,commandId=cid)['state']=='aborted'
    directory=e.bridge('directory',case);assert directory['currentTask']['conversationTaskId']==case['currentTaskId']
    assert e.counts(case)==case['baseline']
    e.write_safe('permanent-reject-safe-abort.json',dict(commandId=cid,injected_transport_status=403,
        actual_agent_tombstone=e.sql('SELECT decision FROM agent_task_control_inbox WHERE command_id=%s',(cid,),database='dianping_intent')[0]['decision'],
        directory=directory,grant_restored=False,passed=True))


def test_sixty_second_budget_stops_before_six_attempts(live_faults):
    """S23时间边界：注入原首次派发时刻已过61秒，不修改次数；应先到60秒即停，不派第2次。"""
    e=live_faults;case=e.seed('single');command,_=e.prepare(case,action='pause');cid=command['commandId'];e.processes[1].stop()
    try:
        assert e.bridge('process',case,commandId=cid)['state']=='prepared'
        e.sql('UPDATE agent_task_commands SET first_dispatched_at=DATE_SUB(UTC_TIMESTAMP(3),INTERVAL 61 SECOND),next_attempt_at=TIMESTAMP %s WHERE command_id=%s',
            ('2000-01-01 00:00:00',cid))
        stopped=e.bridge('process',case,commandId=cid)
        assert stopped['state']=='prepared' and stopped['reconcileStatus']=='needs_attention'
        assert e.sql('SELECT dispatch_count FROM agent_task_commands WHERE command_id=%s',(cid,))[0]['dispatch_count']==1
    finally:e.processes[1].start('/internal/v2/health')
    assert e.counts(case)==case['baseline']
    e.write_safe('sixty-second-budget.json',dict(commandId=cid,dispatch_count=1,injection='数据库首次派发时刻提前61秒；未等待实际61秒，不作性能测量',state=stopped,passed=True))


def test_real_model_result_late_after_pause_cannot_dispatch_tool(live_faults):
    """S12模型部分：真实三层模型已返回、尚未应用时提交暂停，迟到结果不能调用工具或覆盖停点。"""
    e=live_faults;case=e.seed('read');directory=case['directory'];task=directory['currentTask']
    query='帮我看一下门店现在具体有什么营业安排'
    accepted=e.bridge('admit',case,input=dict(requestId=str(uuid.uuid4()),body=query,taskId=task['conversationTaskId'],
        taskVersion=task['taskVersion'],focusVersion=directory['focusVersion'],executable=True))
    request=e.request(case,accepted,query=query)
    marker=e.rt/'model-gate-agent1'/(request['traceId']+'.ready.json');release=marker.with_name(request['traceId']+'.release')
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(e.run,case,request)
        try:
            deadline=time.monotonic()+70
            while not marker.exists() and not future.done() and time.monotonic()<deadline:time.sleep(.1)
            assert marker.exists(),'真实模型未取得可观察返回；环境/模型错误不能算慢响应通过'
            actual=json.loads(marker.read_text(encoding='utf-8'))
            assert actual['source'] in {'decision_model','router_fallback'},'必须实际调用模型成功，不能以本地规则或失败兜底替代'
            started=time.monotonic();command,_=e.prepare(case,action='pause')
            assert e.bridge('process',case,commandId=command['commandId'])['state']=='committed'
            pause_seconds=time.monotonic()-started;assert pause_seconds<10
            frozen=e.storage(case,'load',request).json();release.touch();response=future.result(timeout=15)
        finally:release.parent.mkdir(parents=True,exist_ok=True);release.touch()
    assert response.status_code==200 and e.storage(case,'load',request).json()==frozen
    assert e.counts(case)==case['baseline']
    after=e.bridge('directory',case);assert after['currentTask'] is None
    assert any(t['conversationTaskId']==task['conversationTaskId'] and t['lifecycle']=='paused' for t in after['pausedTasks'])
    e.write_safe('late-real-model.json',dict(commandId=command['commandId'],traceId=request['traceId'],model_result=actual,pause_seconds=pause_seconds,
        business=e.counts(case),late_result_applied=False,passed=True))
