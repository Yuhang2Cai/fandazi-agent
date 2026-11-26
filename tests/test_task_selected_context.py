"""TL-06显式选择证据：新任务仅携带经Spring核验的公开列表引用，不继承其他任务条件或grant。"""
import asyncio
import copy
from types import SimpleNamespace
from tests.task_test_support import task_case
from tests.test_task_input_api import payload
from tests.test_task_input_ownership import decision
from tests.test_context_session import settings
from service.task_inputs import TaskInputCoordinator,TaskInputRequest
from conversation.resolver import resolve


def test_selected_object_is_available_to_new_goal_without_foreign_history(task_case):
    """真实Agent MySQL保存归属回执；分类/抽槽为检查实际固定快照的替身，不计为在线模型。"""
    c=task_case;raw=payload(c);raw['query']='查询这家营业时间'
    reference=dict(presentationId='synthetic-selection',version=1,ordinal=1)
    proof=dict(presentationId='synthetic-selection',version=1,resourceType='store',orderedIds=['synthetic-selected-store'],sourceMessageId='synthetic-display-source')
    raw['selectedContext']=dict(selectionRef=reference,presentationEvidence=[proof]);seen=[]
    def classify(query,trace,context_supplier):
        session=context_supplier();seen.append(session)
        assert session.resolution['bindings'][0]['resource_id']=='synthetic-selected-store'
        assert all(row.run_id.startswith('input-') for row in session.snapshot.events)
        assert session.snapshot.constraints==() and session.snapshot.pending==()
        return SimpleNamespace(intent='store_info')
    async def extract(query,context,intent,session):
        assert context==raw['selectedContext'];return dict(status='ready',purpose='query')
    async def semantic(query,tasks):return decision(query)
    engine=SimpleNamespace(classifier=SimpleNamespace(decide=classify),extractor=SimpleNamespace(interpret=extract),context_settings=settings(),context_resolver=resolve)
    coordinator=TaskInputCoordinator(engine,c['store'],semantic)
    result=asyncio.run(coordinator.interpret(TaskInputRequest.model_validate(raw)))
    assert result['action']=='insert' and result['intent']=='store_info' and len(seen)==1
    changed=copy.deepcopy(raw);changed['selectedContext']['selectionRef']['ordinal']=2
    # 即使原requestId已有回执，改变选择内容也必须拒绝，不能沿用原对象身份。
    from conversation.tasks import TaskConflict
    import pytest
    with pytest.raises((TaskConflict,ValueError)):asyncio.run(coordinator.interpret(TaskInputRequest.model_validate(changed)))
