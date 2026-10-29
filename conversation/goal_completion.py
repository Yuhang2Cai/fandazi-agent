"""AG08目标初始化前停点的有限完成规则；协调器与持久事务共同使用，不授予工具或恢复权限。"""


def is_uninitialized_stop(state, result, goal):
    """仅接受尚无目标、计划、动作和效果的原失败或规划澄清；不修改检查点或伪造目标事件。

    目标初始化前模型/规划可合法失败或等待目标说明。此时业务合同尚不存在，不能凭空构造goal_outcomes，
    也不能把该例外用于已初始化目标、未完成候选或不确定写。数据库提交还须重查这些前置。
    """
    if not isinstance(state,dict) or not isinstance(result,dict) or not isinstance(goal,dict):return False
    if result.get('schemaVersion')!='2.3' or result.get('status') not in {'failed','waiting_input'} or state.get('status')!=result.get('status'):return False
    # 只关闭完全空的初始化状态；保留原失败错误，不允许准备/写入历史通过缺事件消失。
    if any(state.get(key) for key in ('plan','taskActions','completedTasks','goalEvidenceRefs','goalOutcomes',
        'goalRevisionRequestId','uncertain','inFlightWrite','prepared')):return False
    if (goal.get('goalRevision'),goal.get('planRevision'),goal.get('effectVersion'))!=(1,1,0):return False
    if any(goal.get(key) for key in ('goalContracts','evidenceRefs','goalOutcomes','planRevisions','activeRequestId','pendingRequestId')):return False
    events=result.get('events')
    if not isinstance(events,list) or not 2<=len(events)<=5 or events[0].get('eventType')!='run_started':return False
    # 分类可以在首次停点前发出有限进度与意图；工具进度、正文、卡片与确认停点均不属于本例外。
    for event in events[1:-1]:
        if event.get('status')!='running':return False
        if event.get('eventType')=='intent_decided':continue
        if event.get('eventType')=='progress' and event.get('payload',{}).get('stepId')=='classify':continue
        return False
    if events[0].get('status')!='running' or events[-1].get('status')!=result['status']:return False
    if result['status']=='failed':
        return (events[-1].get('eventType')=='error' and isinstance(result.get('error'),dict)
            and bool(result['error']) and events[-1].get('payload')==result['error'])
    # 尚未建立合同的图只能追问目标/可信城市；要求与持久等待问题完全相同，不能借例外展示业务候选。
    expected_key={'goal_clarification':'query','cityCode':'cityCode'}.get(state.get('phase'))
    payload=events[-1].get('payload',{})
    return (expected_key is not None and events[-1].get('eventType')=='input_required'
        and set(payload)=={'question','inputKey','candidates'} and payload.get('inputKey')==expected_key
        and payload.get('candidates')==[] and bool(state.get('awaitingQuestion'))
        and payload.get('question')==state['awaitingQuestion'] and 'error' not in result)
