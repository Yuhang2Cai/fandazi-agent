"""TL-06真实MySQL归属回执：一次解释、正文冲突和完整scope隔离，不执行业务工具。"""
import pytest
from tests.task_test_support import task_case
from conversation.tasks import TaskConflict
from conversation.models import ConversationScope


def test_input_decision_persists_first_result_and_rejects_changed_body(task_case):
    """重建Store和重复同请求必须回首次分类；模型后来给相反归属也不能覆盖。"""
    c=task_case;store=c['store'];scope=c['scope']
    result={'action':'insert','intent':'store_info','newRequest':'先查营业时间'}
    assert store.input_decision(scope,'input','fingerprint') is None
    assert store.save_input_decision(scope,'input','fingerprint',result)==result
    assert store.save_input_decision(scope,'input','fingerprint',{'action':'cancel'})==result
    from conversation.task_store import TaskStore
    rebuilt=TaskStore(c['runs'],c['ledger'])
    assert rebuilt.input_decision(scope,'input','fingerprint')==result
    with pytest.raises(TaskConflict):rebuilt.input_decision(scope,'input','different-body')
    foreign=ConversationScope(user_id='foreign',session_id=scope.session_id,epoch=scope.epoch)
    assert rebuilt.input_decision(foreign,'input','fingerprint') is None


def test_task_history_uses_immutable_scope_binding(task_case):
    """公开历史绑定不靠同名taskId，另一epoch不能召回原run；当前认领接口还须owner。"""
    c=task_case;f=c['fence'];scope=c['scope'];task=f['conversationTaskId']
    assert c['store'].task_history_runs(scope,task)==frozenset({f['runId']})
    assert c['store'].runs_for_task(f,c['owner'])==frozenset({f['runId']})
    foreign=ConversationScope(user_id=scope.user_id,session_id=scope.session_id,epoch='foreign-epoch')
    assert c['store'].task_history_runs(foreign,task)==frozenset()


def test_production_claim_rejects_missing_ownership_before_workflow(task_case):
    """生产路径即使持有真实Spring许可也须有先验证归属，不能绕过解释入口直接填退款原因。"""
    c=task_case
    # 已认领回读也须先核对生产前置；TL-05显式组件调用默认不启用此新增集成前置。
    with pytest.raises(TaskConflict,match='归属'):
        c['store'].claim(c['request'],c['authoritative'],require_input_decision=True)
