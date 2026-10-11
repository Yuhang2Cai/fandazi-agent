"""CC-10消融契约：近期窗口仅看最近三轮，不能携带远期派生对象、纠正或摘要。"""
import importlib.util
from pathlib import Path
from conversation.models import ConversationScope,ConversationEvent,ContextSnapshot


def test_recent_ablation_drops_old_facts_without_changing_version():
    """相同原始前缀只裁视图，不裁存储或更改CAS版本；完整快照仍保留旧事实。"""
    path=Path(__file__).with_name('context_recent_app.py')
    assert path.exists(),'近期窗口消融适配器尚未实现'
    spec=importlib.util.spec_from_file_location('context_recent_app',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    events=tuple(ConversationEvent(source_id='source-'+str(i),turn_seq=i,event_seq=0,run_id='run',trace_id='trace',kind='user',body={'text':'原句'+str(i)}) for i in range(1,7))
    snapshot=ContextSnapshot(scope=ConversationScope(user_id='synthetic',session_id='synthetic',epoch='epoch'),version=17,events=events,
        entities=({'entity_key':'store:old'},),summaries=({'text':'旧摘要'},),pending=({'run_id':'old'},))
    recent=module.recent_view(snapshot)
    assert [row.turn_seq for row in recent.events]==[4,5,6]
    assert recent.version==17 and recent.scope==snapshot.scope and not recent.entities and not recent.summaries and not recent.pending
    assert len(snapshot.events)==6 and snapshot.entities,'不能反向修改完整方案的同一前缀'
