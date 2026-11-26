"""F02合成事实准备：消费真实受理原文与保存停点，走产品事件投影和MySQL账本。

候选字段由人工冻结，不调用意图模型；该证据仅证明重启/回退后的持久保留，语义识别留08。
"""
from conversation.models import ConversationEvent
from conversation.facts import validate_candidate

QUERY='人均100元，人均改成80元，等待选择餐饮，不自动下单。'
"""唯一准备原文；金额单位及纠正关系明确，不能把无单位预算解释为人均。"""


def prepare_events(snapshot,run_id,query,state):
    """先核同主体/同run原文及停点，再生成三个带原来源的事件；不写数据库。"""
    users=[e for e in snapshot.events if e.kind=='user' and e.run_id==run_id and e.body.get('text')==query]
    if (query!=QUERY or len(users)!=1 or state.get('runId')!=run_id
            or state.get('userId')!=snapshot.scope.user_id or state.get('sessionId')!=snapshot.scope.session_id
            or state.get('phase')!='waiting_input' or state.get('status')!='waiting_user'):
        raise ValueError('fault_context_source_or_stop_missing')
    user=users[0];seq=max(e.event_seq for e in snapshot.events if e.source_id==user.source_id)+1
    def candidate(text,value):
        """严格原句位置及分单位值；真正生效仍由产品validate_candidate复核。"""
        start=query.index(text)
        return dict(field='budget_per_person_cents',value=value,raw=text,start=start,end=start+len(text),
                    operation='set',scope='current_run',confidence=1.0)
    first=candidate('人均100元',10000)
    original=validate_candidate(query,first,user.source_id+':0',())
    changed=candidate('人均改成80元',8000);changed.update(operation='replace',supersedes=original['fact_id'])
    correction=validate_candidate(query,changed,user.source_id+':0',(original,))
    if original['status']!='active' or correction['status']!='active':raise ValueError('fault_context_candidate_invalid')
    # 待办仅来自真实私有检查点的公开字段，不携带授权、确认或内部执行键。
    bodies=(('constraint',{'candidate':first}),('correction',{'candidate':changed}),
        ('pending',{'run_id':run_id,'intent':state.get('intent'),'phase':state['phase'],
                    'status':'waiting_input','business_phase':'selection','goals':[]}))
    return tuple(ConversationEvent(source_id=user.source_id,turn_seq=user.turn_seq,event_seq=seq+i,
        run_id=run_id,trace_id=user.trace_id,kind=kind,body=body) for i,(kind,body) in enumerate(bodies))


def seed_context(store,scope,request):
    """一次真实版本CAS追加；失败不重试，调用者必须已消费唯一准备额度。"""
    snapshot=store.ledger.load_snapshot(scope);state=store.runs.load(request.run_id)
    events=prepare_events(snapshot,request.run_id,request.query,state or {})
    result=store.ledger.append_events(scope,events,snapshot.version)
    if result.status!='accepted':raise ValueError('fault_context_append_failed')
    return read_context(store,scope,request.run_id)


def read_context(store,scope,run_id):
    """经真实任务绑定验证后回读公开事实；不接受父侧预期字典替代数据库状态。"""
    from service.telemetry import recorder
    # 只记录实际调用投影的成功或失败；恢复后不发新业务，也不伪造空心跳/最后落盘时间。
    with recorder.span('snapshot.project'):
        result=store.task_context_snapshot(scope,run_id,{run_id})
    return dict(entities=list(result.entities),constraints=list(result.constraints),
                corrections=list(result.corrections),pending=list(result.pending),source_gap=result.source_gap)
