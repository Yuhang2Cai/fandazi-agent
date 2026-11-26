"""TL-06新增13×6组件矩阵：任务归属、对象、限制、纠正、停点、工具分别实测。

原AG02矩阵单独保留；本文件不把模型替身或78组件断言算作真实在线模型/业务执行次数。
"""
import asyncio
import pytest
from conversation.models import ContextSnapshot,ConversationScope,ConversationEvent
from conversation.task_context import project_task_snapshot
from conversation.session import ContextSession
from conversation.intent_policy import IntentPolicy
from tests.test_context_session import settings
from tests.test_context_intent_rule_matrix import CASES
from tests.test_task_input_ownership import directory,decision
from conversation.task_interpreter import TaskInterpreter


def snapshot_for(intent,kind,field):
    """同类意图在两个任务交错，双方均合法事实；验证隔离依赖run绑定而非意图标签。"""
    events=[]
    for turn,run in [(1,'own'),(2,'foreign')]:
        resource=kind or 'store';identifier=run+'-'+resource
        raw='2份' if field=='quantity' else '每份预算80元' if field=='budget_per_deal_cents' else identifier if field and field.endswith('_id') else run+'合成正文'
        value=2 if field=='quantity' else 8000 if field=='budget_per_deal_cents' else raw
        source='src-'+run
        def event(seq,event_kind,body):
            """每项来源固定在真实合成原句轮内，不能通过客户端task字段伪造归属。"""
            return ConversationEvent(source_id=source,turn_seq=turn,event_seq=seq,run_id=run,trace_id='trace',kind=event_kind,body=body)
        events.extend([event(0,'user',{'text':raw}),event(1,'tool_result',{'validated':True,'tool_name':'synthetic_verified_read',
            'objects':[dict(entity_key=resource+':'+identifier,resource_type=resource,resource_id=identifier,facts={'name':run},
            source_refs=[source+':1'],provenance='backend_verified',observed_turn=turn)]}),
            event(2,'pending',{'intent':intent,'run_id':run,'status':'waiting_input','phase':'waiting_input','objects':{}})])
        if field:
            candidate=dict(field=field,value=value,raw=raw,start=0,end=len(raw),scope='current_run',confidence=1.0,operation='set')
            events.extend([event(3,'constraint',{'candidate':candidate}),event(4,'correction',{'candidate':candidate})])
    return ContextSnapshot(scope=ConversationScope(user_id='synthetic',session_id='session',epoch='epoch'),version=1,events=tuple(events))


@pytest.mark.parametrize('intent,kind,field,purpose,tool',CASES,ids=[row[0] for row in CASES])
@pytest.mark.parametrize('component',['ownership','objects','constraints','corrections','pending','tools'])
def test_task_six_components_per_intent(intent,kind,field,purpose,tool,component):
    """逐项核对同类外任务不穿透；公开事实不能替代工具实时资格或确认。"""
    fixed=project_task_snapshot(snapshot_for(intent,kind,field),'own',{'own'})
    session=ContextSession(fixed,'own',settings(),task_run_ids={'own'})
    facts=session.facts(intent)
    if component=='ownership':
        query='你好' if intent=='greeting' else '合成'+intent+'原句'
        action='no_task' if intent in {'greeting','chitchat','out_of_scope'} else 'insert' if intent=='faq' else 'continue'
        async def semantic(text,tasks):
            return decision(text,action,'task-0' if action=='continue' else None,3 if action=='continue' else None)
        result=asyncio.run(TaskInterpreter(semantic).interpret(query,directory(),waiting_field='reason'))
        assert result.action==action
        assert result.target_task_id==('task-0' if action=='continue' else None)
    elif component=='objects':
        assert all('foreign' not in str(row) for row in facts['entities'])
        assert bool(facts['entities'])==bool(kind)
    elif component in {'constraints','corrections'}:
        assert all('foreign' not in str(row) for row in facts[component])
        assert bool(facts[component])==bool(field)
    elif component=='pending':
        selected=[row['run_id'] for row in facts['pending']]
        assert selected==([] if intent in {'greeting','chitchat','faq','out_of_scope'} else ['own'])
        assert all(row.run_id=='own' for row in fixed.events)
    else:
        # 对象即使同类同名也不能借外任务事实通过；所有写动作还须本轮真实grant和版本。
        policy=IntentPolicy.load()
        assert len(policy.tools)==17
        for name in ['create_group_buy_order','pay_mock_order','request_refund','submit_complaint']:
            assert policy.evaluate(intent,purpose,'initial',name,objects=facts['entities'])['verdict']!='allow'
        if tool:
            assert policy.evaluate(intent,purpose,'initial',tool,objects=facts['entities'])['verdict']=='allow'
        elif intent in {'greeting','chitchat','out_of_scope'}:
            assert all(policy.evaluate(intent,purpose,'initial',name)['verdict']!='allow' for name in policy.tools)


def test_selection_followup_is_narrow_and_purchase_always_new_task():
    """推荐结束只允许审核表内且同对象的读取跟进，开始购买不能继承选择任务确认。"""
    from conversation.task_policy import same_task_followup,task_kind
    task=dict(taskKind='selection',intent='store_recommendation',lifecycle='active',activeRunId=None,stopPoint={'kind':'awaiting_followup'})
    assert same_task_followup(task,'store_recommendation','query')
    assert not same_task_followup(task,'store_info','query')
    assert same_task_followup(task,'store_info','query',object_source_verified=True)
    assert not same_task_followup(task,'group_buy_order','purchase',object_source_verified=True)
    assert task_kind('group_buy_order','query')=='lookup' and task_kind('group_buy_order','purchase')=='transaction'
