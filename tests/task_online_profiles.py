"""TL-09在线样本真实停点前置：从正式消息生成字段/确认停点，禁止伪造run或grant。

本模块只读取setup.profile，不接受expected。前置是否成立按固定产品阶段检查；
失败必须中止整轮，不把未到达停点的字段/确认样本换成简单应答以凑足质量分母。
"""
from tests.task_live_chain_support import seed_resources,message,confirmation,run_state


# 四种前置均通过真实生产业务链路建立，不能用测试SQL写Agent检查点或确认资格。
PROFILES=frozenset({'purchase_confirmation','refund_reason','complaint_input','selection_followup'})


def prepare_profile(environment,setup):
    """创建合成身份→目录资源→正式业务消息→核实际停点，返回真实case与可选本轮确认。

    setup中的intent仍表示原业务类别，profile只选前置流程；固定原文不来自金标，
    引用资源ID由本次真实目录创建。前置业务计数由观测器在该函数返回后取基线。
    """
    profile=setup.get('profile')
    if profile not in PROFILES:raise ValueError('未知真实停点前置')
    if setup.get('current') is not False or setup.get('paused',0)!=0:raise ValueError('真实停点须从无前台/暂停任务开始')
    case=environment.seed({key:value for key,value in setup.items() if key!='profile'})
    resources=seed_resources(environment,case,voucher=profile=='refund_reason')
    if profile=='purchase_confirmation':
        _,result=message(environment,case,'购买套餐'+resources['dealId']+'，数量1份')
        verified=confirmation(environment,case,result)
        state=run_state(environment,case)
        assert state['action']=='create_group_buy_order' and state['status']=='waiting_confirmation'
    elif profile=='refund_reason':
        _,result=message(environment,case,'申请退款，券号'+resources['voucherId']);verified=None
        state=run_state(environment,case)
        assert state['intent']=='refund_after_sale' and state['phase']=='reason' and not state['slots'].get('reason')
    elif profile=='complaint_input':
        _,result=message(environment,case,'我要投诉门店'+resources['storeId']);verified=None
        state=run_state(environment,case)
        assert state['intent']=='complaint' and state['status']=='waiting_input' and state['phase']=='subject'
    else:
        _,result=message(environment,case,'查询门店'+resources['storeId']+'的团购套餐');verified=None
        task=environment.directory(case)['currentTask'];state=run_state(environment,case)
        assert task['intent']=='deal_recommendation' and task['stopPoint']['kind']=='awaiting_followup'
    # 目标别名只绑定实际已创建前台；后续评分不能用原前置空目录推断不存在的目标。
    task=environment.directory(case)['currentTask'];assert task is not None
    case['roles']['current']=task['conversationTaskId']
    environment.safe(case['sessionId']+'-profile.json',dict(profile=profile,session_id=case['sessionId'],
        task_id=task['conversationTaskId'],run_id=task['activeRunId'] or task['lastRunId'],intent=task['intent'],
        stop_point=task['stopPoint'],business_baseline=environment.business(case)))
    return case,verified
