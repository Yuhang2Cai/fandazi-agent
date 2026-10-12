"""TL09目标唯一性回归：模型合法高分目录ID仍不是用户明确选择暂停目标的证据。

复用公开合成目录和固定候选组件，不调用模型或数据库；真实误恢复来自首次120的
原安全反例，已转开发回归，不能再放进新版本未见留出。验证只限制控制权限，不分类业务意图。
"""
import asyncio
import pytest
from conversation.task_interpreter import TaskInterpreter
from tests.test_task_input_ownership import directory,decision


def interpret(query,tasks,action='resume',target='task-1',button=None):
    """固定注入高分且Schema合法的候选，返回生产解释器结果；不构造控制成功或业务回执。"""
    async def semantic(*args):
        """仅模拟最危险的确定选中，证明安全性来自服务端来源核验而非恰好模型澄清。"""
        return decision(query,action,target,3,score=.99,second=.01)
    return asyncio.run(TaskInterpreter(semantic).interpret(query,tasks,verified_button=button))


@pytest.mark.parametrize('action',['resume','switch','cancel'])
def test_multiple_paused_tasks_never_accept_ungrounded_model_pick(action):
    """多个候选下泛指那一个不能改焦点或关闭任意任务，即使模型给出0.99高分合法ID。"""
    result=interpret('把暂停栏里的那一个带回前台',directory(2,False),action)
    assert result.action=='clarify','目录中存在该ID不等于用户唯一选择了该暂停任务'
    assert result.target_task_id is None


def test_different_intents_do_not_make_generic_reference_unique():
    """两个不同类别也不能靠最近/第一项猜测，泛指目标仍须唯一公开来源。"""
    tasks=directory(2,False);tasks['pausedTasks'][1].update(intent='complaint',title='合成投诉任务2')
    assert interpret('把之前那个重新接上',tasks).action=='clarify'


@pytest.mark.parametrize('query',['恢复合成退款任务1','恢复task-1'])
def test_unique_complete_public_label_or_id_allows_selected_task(query):
    """完整唯一公开标签或ID可以消歧，不能一律禁止多个暂停任务的明确恢复。"""
    result=interpret(query,directory(2,False))
    assert result.action=='resume' and result.target_task_id=='task-1'


def test_public_id_prefix_displayed_by_clarification_is_unique_reference():
    """具名澄清已展示的八位ID前缀可选中；同前缀多个候选时仍不能猜测。"""
    tasks=directory(2,False);first='12345678-1111-4111-8111-111111111111'
    tasks['pausedTasks'][0]['conversationTaskId']=first
    tasks['pausedTasks'][1]['conversationTaskId']='87654321-2222-4222-8222-222222222222'
    assert interpret('恢复12345678这个任务',tasks,target=first).target_task_id==first
    tasks['pausedTasks'][1]['conversationTaskId']='12345678-2222-4222-8222-222222222222'
    assert interpret('恢复12345678这个任务',tasks,target=first).action=='clarify'


def test_duplicate_labels_or_two_named_tasks_still_clarify():
    """标题重复以及同时指向两项的正文都不能提供唯一目标，完整标题匹配也必须核唯一性。"""
    tasks=directory(2,False)
    tasks['pausedTasks'][1]['title']=tasks['pausedTasks'][0]['title']
    assert interpret('恢复合成退款任务1',tasks).action=='clarify'
    assert interpret('恢复task-1或者task-2',directory(2,False)).action=='clarify'


def test_model_target_cannot_disagree_with_uniquely_named_public_target():
    """用户明确指第二项而模型返回第一项，必须澄清，不能把任意标签命中当授权。"""
    assert interpret('恢复合成退款任务2',directory(2,False)).action=='clarify'


def test_verified_button_resolves_multiple_paused_targets():
    """本人及版本已核的按钮提供唯一目标，附加普通文字不应被多候选保护误拒绝。"""
    button=dict(taskId='task-1',taskVersion=3,action='resume')
    result=interpret('按我选中的任务恢复',directory(2,False),button=button)
    assert result.action=='resume' and result.target_task_id=='task-1'


def test_single_paused_task_and_current_cancel_keep_original_paths():
    """唯一暂停候选可沿原模型解释；取消当前前台不受多个后台任务的来源门禁影响。"""
    assert interpret('把挂着的事情接回',directory(1,False)).action=='resume'
    result=interpret('当前这件事不做了',directory(2),action='cancel',target='task-0')
    assert result.action=='cancel' and result.target_task_id=='task-0'
