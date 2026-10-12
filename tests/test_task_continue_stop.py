"""TL-09自然继续防回归：展示原停点不新建业务run，明确字段跟进仍保留原分类/解释流程。"""
import asyncio
from types import SimpleNamespace
from tests.task_test_support import task_case
from tests.test_task_input_api import coordinator,payload
from tests.test_task_input_ownership import decision
from service.task_inputs import TaskInputCoordinator,TaskInputRequest


def test_semantic_continue_only_displays_existing_stop_without_reclassification(task_case):
    """真实开发三例回归：高分且目标正确的纯继续不再被终态run跟进分类降成无任务或插入。"""
    c=task_case;engine,counts=coordinator(c);raw=payload(c);raw['query']='继续现在这个任务'
    front=raw['directory']['currentTask'];front.update(taskKind='selection',intent='deal_recommendation',activeRunId=None)
    front['stopPoint']=dict(kind='awaiting_followup',awaitingField=None,goalId=None)
    async def semantic(query,directory):
        """组件模型明确声明只展示停点；仍需产品校验两候选/原文区间/精确目标版本。"""
        counts['semantic']+=1
        return {**decision(query,'continue',front['conversationTaskId'],front['taskVersion']), 'reasonCode':'show_current_stop'}
    engine.task_inputs=TaskInputCoordinator(engine,c['store'],semantic)
    result=asyncio.run(engine.task_inputs.interpret(TaskInputRequest.model_validate(raw)))
    assert result['action']=='continue' and result['targetTaskId']==front['conversationTaskId'],'纯继续须保留原任务停点，不可新业务分类'
    assert counts==dict(classify=0,interpret=0,semantic=1)
    assert c['runs'].load(c['request'].run_id)==c['before_input']


def test_new_filter_answer_still_classifies_same_task_followup(task_case):
    """纯展示与新增限制必须分开：每份预算仍分类/解释，不能被展示快捷路径吞掉。"""
    c=task_case;engine,counts=coordinator(c);raw=payload(c);raw['query']='每份120元以内'
    front=raw['directory']['currentTask'];front.update(taskKind='selection',intent='deal_recommendation',activeRunId=None)
    front['stopPoint']=dict(kind='awaiting_followup',awaitingField=None,goalId=None)
    def classify(*args,**kwargs):
        """组件输入固定原推荐类，计数确保字段路径仍经过业务分类。"""
        counts['classify']+=1;return SimpleNamespace(intent='deal_recommendation')
    async def semantic(query,directory):
        """有新限制的继续不是纯展示；该原因不能命中show_current_stop快捷分支。"""
        counts['semantic']+=1
        return {**decision(query,'continue',front['conversationTaskId'],front['taskVersion']),'reasonCode':'same_selection_filter'}
    engine.classifier.decide=classify;engine.task_inputs=TaskInputCoordinator(engine,c['store'],semantic)
    result=asyncio.run(engine.task_inputs.interpret(TaskInputRequest.model_validate(raw)))
    assert result['action']=='continue' and counts==dict(classify=1,interpret=1,semantic=1)


def test_display_reason_cannot_bypass_stale_target_validation(task_case):
    """即使模型声明纯展示，旧版本候选仍必须先被语义校验拒绝，无分类或任务副作用。"""
    c=task_case;engine,counts=coordinator(c);raw=payload(c);raw['query']='展示当前任务停点'
    front=raw['directory']['currentTask']
    async def semantic(query,directory):
        """明确模拟旧版本模型建议，不提供任何真实业务成功回执。"""
        return {**decision(query,'continue',front['conversationTaskId'],front['taskVersion']-1),'reasonCode':'show_current_stop'}
    engine.task_inputs=TaskInputCoordinator(engine,c['store'],semantic)
    result=asyncio.run(engine.task_inputs.interpret(TaskInputRequest.model_validate(raw)))
    assert result['action']=='clarify' and counts['classify']==0
