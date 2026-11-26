"""TL-06任务事实隔离：合成来源展示同名goal/同资源ID不能穿透可信task—run边界。"""
from conversation.models import ContextSnapshot,ConversationScope,ConversationEvent
from conversation.session import ContextSession
from tests.test_context_session import settings


def task_snapshot():
    """当前任务两次run与另一任务交错；后者故意覆盖相同实体，暴露先聚合后过滤的错误。"""
    events=[]
    for turn,run,text in [(1,'same-task-old','本任务人均80元'),(2,'foreign-run','私密行程人均99元'),(3,'current-run','继续推荐')]:
        source='source-'+run
        events.append(ConversationEvent(source_id=source,turn_seq=turn,event_seq=0,run_id=run,trace_id='trace',kind='user',body={'text':text}))
        events.append(ConversationEvent(source_id=source,turn_seq=turn,event_seq=1,run_id=run,trace_id='trace',kind='tool_result',body={
            'validated':True,'tool_name':'get_store_detail','objects':[dict(entity_key='store:shared',resource_type='store',resource_id='shared',
            provenance='backend_verified',facts={'name':text},source_refs=[source+':1'],observed_turn=turn)]}))
        events.append(ConversationEvent(source_id=source,turn_seq=turn,event_seq=2,run_id=run,trace_id='trace',kind='pending',
            body={'run_id':run,'phase':'waiting_input','status':'waiting_input','goals':[{'goal_id':'goal-common'}]}))
        if run!='current-run':
            start=text.index('人均');raw=text[start:]
            events.append(ConversationEvent(source_id=source,turn_seq=turn,event_seq=3,run_id=run,trace_id='trace',kind='constraint',body={'candidate':dict(
                field='budget_per_person_cents',value=8000 if turn==1 else 9900,raw=raw,start=start,end=len(text),operation='set',
                scope='current_goal',goal_ref='goal-common',confidence=1.0)}))
    from conversation.projection import project_facts
    return project_facts(ContextSnapshot(scope=ConversationScope(user_id='synthetic',session_id='session',epoch='epoch'),version=9,events=tuple(events),
        summaries=({'text':'其他任务私密摘要'},)))


def session():
    """模拟协调器已经由MySQL不可变绑定读取的可信run集合；不能由请求context上传。"""
    value=ContextSession(task_snapshot(),'current-run',settings())
    value.task_run_ids=frozenset({'current-run','same-task-old'})
    return value


def test_same_goal_name_cannot_import_foreign_task_constraints():
    """同名goal不是跨任务授权，旧实现仅比较goal字符串会泄露另一任务限制/纠正。"""
    result=session()._scoped('goal-common')
    assert [row['value'] for row in result.constraints]==[8000]
    assert all('foreign-run' not in str(row) for row in result.corrections)


def test_foreign_raw_history_and_summary_never_reach_model_snapshot():
    """隔离必须发生在原始事件/摘要层，不能只过滤必要事实后仍把退款原句放入近期历史。"""
    result=session()._scoped(None)
    assert all(row.run_id!='foreign-run' for row in result.events)
    assert result.summaries==()


def test_same_task_followup_keeps_objects_but_terminal_pending_is_not_restored():
    """推荐跟进保留同任务对象，终态run未完成事项不能复制到新run。"""
    result=session()._scoped(None)
    assert result.entities and all('私密行程' not in str(row) for row in result.entities)
    assert [row['run_id'] for row in result.pending]==['current-run']


def test_serialized_model_request_has_no_other_task_raw_history_or_summary():
    """核对实际分类请求JSON，不能只检派生facts却让原退款正文/全会话摘要漏进模型消息。"""
    scoped=ContextSession(task_snapshot(),'current-run',settings(window_tokens=64000),task_run_ids={'current-run','same-task-old'})
    request=scoped.render('heavy_classify','继续推荐',{'model':'synthetic-test','messages':[]},intent='store_recommendation')
    assert '私密行程' not in str(request) and '其他任务私密摘要' not in str(request) and 'foreign-run' not in str(request)
    assert '本任务人均80元' in str(request)
