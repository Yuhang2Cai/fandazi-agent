"""F02停点来源验证：准备数据必须走真实公开投影，不能靠自定义字典冒充上下文。"""
from pathlib import Path
import pytest
from conversation.models import ConversationScope,ContextSnapshot,ConversationEvent


def api():
    """指定缺失能力断言，避免把导入错误当成预期失败。"""
    assert Path('tests/ag07_operations/fault_context.py').exists(), '缺少真实上下文准备与回读'
    from tests.ag07_operations.fault_context import prepare_events,QUERY
    return prepare_events,QUERY


def test_projected_constraint_correction_and_pending_keep_real_source():
    """同次受理原文中的100→80保持纠正关系；待办来自实际保存停点。"""
    build,query=api()
    from conversation.projection import project_facts
    scope=ConversationScope(user_id='u',session_id='s',epoch='e')
    user=ConversationEvent(source_id='src',turn_seq=1,event_seq=0,run_id='r',trace_id='t',kind='user',body={'text':query})
    snapshot=ContextSnapshot(scope=scope,version=1,events=(user,))
    state={'runId':'r','userId':'u','sessionId':'s','phase':'waiting_input','status':'waiting_user','intent':'deal_recommendation'}
    events=build(snapshot,'r',query,state)
    result=project_facts(snapshot.model_copy(update={'events':snapshot.events+events}))
    assert [(v['value'],v['status']) for v in result.constraints]==[(10000,'superseded'),(8000,'active')]
    assert len(result.corrections)==1 and result.corrections[0]['supersedes']==result.constraints[0]['fact_id']
    assert result.pending[0]['run_id']=='r' and result.pending[0]['phase']=='waiting_input'


@pytest.mark.parametrize('failure',['missing_source','wrong_text','wrong_owner','wrong_stop'])
def test_invalid_preparation_cannot_become_persistence_proof(failure):
    """缺原文/错主体/非停点必须在写账本前拒绝，不能只存一份验收预期字段。"""
    build,query=api();scope=ConversationScope(user_id='u',session_id='s',epoch='e')
    user=ConversationEvent(source_id='src',turn_seq=1,event_seq=0,run_id='r',trace_id='t',kind='user',body={'text':query})
    snapshot=ContextSnapshot(scope=scope,version=1,events=() if failure=='missing_source' else (user,))
    state={'runId':'r','userId':'u','sessionId':'s','phase':'waiting_input','status':'waiting_user','intent':'deal_recommendation'}
    if failure=='wrong_owner':state['userId']='other'
    if failure=='wrong_stop':state['phase']='completed'
    with pytest.raises(ValueError):build(snapshot,'r','不同正文' if failure=='wrong_text' else query,state)


def test_real_projection_boundary_emits_activity_without_business_execution():
    """恢复夹具只读投影也必须有真实跨度；无活动不能靠虚构心跳宣称日志恢复。"""
    from types import SimpleNamespace
    from service.telemetry import operations_scope
    from tests.ag07_operations.fault_context import read_context
    rows=[];calls=[]
    class Sink:
        """仅记录实际观测出口，不模拟业务执行或日志落盘成功。"""
        def offer(self,value):
            """收集待输出的事件，供核对调用与跨度一一对应。"""
            rows.append(value);return True
    def snapshot(scope,run,allowed):
        """代表只读投影边界，不包含模型/写库操作。"""
        calls.append((scope,run,allowed));return SimpleNamespace(entities=(),constraints=(),corrections=(),pending=(),source_gap=False)
    with operations_scope({'sink':Sink(),'fields':{'service':'agent','instanceId':'a'*32,'releaseId':'b'*40}}):
        actual=read_context(SimpleNamespace(task_context_snapshot=snapshot),'scope','run')
    assert len(calls)==1 and actual['source_gap'] is False
    assert len(rows)==1 and rows[0]['eventType']=='stage' and rows[0]['stage']=='snapshot.project' and rows[0]['status']=='ok'
