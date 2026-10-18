"""TL-06归属控制：退款自由文本先解释；完整整句、两个候选和Unicode证据严格复核。"""
import copy
import asyncio
import pytest
import yaml
from pathlib import Path
from conversation.task_interpreter import TaskInterpreter


def directory(paused=0,current=True):
    """仅合成任务公开摘要；测试调用不涉及私人正文或授权凭证。"""
    def row(i,lifecycle):
        return dict(conversationTaskId='task-'+str(i),taskVersion=3,executionGeneration=2,taskKind='transaction',intent='refund_after_sale',
            lifecycle=lifecycle,title='合成退款任务'+str(i),stopPoint=dict(kind='waiting_input',awaitingField='reason',goalId=None),
            activeRunId='run-'+str(i),lastRunId='run-'+str(i),availableActions=['pause','cancel'] if lifecycle=='active' else ['resume','cancel'])
    return dict(schemaVersion='2.2',focusVersion=4,throughTaskEventId=0,currentTask=row(0,'active') if current else None,
        pausedTasks=[row(i+1,'paused') for i in range(paused)])


def decision(query,action='insert',target=None,version=None,score=0.97,second=0.1):
    """返回两个互异合成候选；模型只是建议，解释器必须自行检查目录和原文。"""
    evidence=dict(kind='text_span',start=0,end=len(query))
    return dict(candidates=[dict(controlAction=action,targetTaskId=target,targetTaskVersion=version,score=score,evidence=evidence),
        dict(controlAction='clarify',targetTaskId=None,targetTaskVersion=None,score=second,evidence=evidence)],
        newRequestSpan=evidence if action=='insert' else None,reasonCode='synthetic-r2')


def test_refund_insert_is_not_reason():
    """当前等原因也不能直接吞掉营业时间插问；语义归属只取原文新目标。"""
    query='先查一下门店营业时间';calls=[]
    async def semantic(text,tasks):
        calls.append(text);return decision(text)
    result=asyncio.run(TaskInterpreter(semantic).interpret(query,directory(),waiting_field='reason'))
    assert result.action=='insert' and result.new_request==query and calls==[query]


def test_exact_continue_with_two_paused_tasks_never_guesses_latest():
    """无前台且两个暂停候选只澄清；有前台时继续当前，禁止猜最近暂停任务。"""
    interpreter=TaskInterpreter()
    ambiguous=asyncio.run(interpreter.interpret('继续',directory(2,False)))
    current=asyncio.run(interpreter.interpret('继续',directory(2)))
    assert ambiguous.action=='clarify' and current.action=='continue' and current.target_task_id=='task-0'


def test_empty_directory_inserts_the_original_request_without_ownership_model():
    """没有任何任务时不存在归属歧义，应保留整段原文进入十三类链路且不调用归属模型。"""
    calls=[];query='购买这个套餐，数量1份'
    async def semantic(text,tasks):
        """若空目录仍调用模型则使测试失败，防止无意义外部依赖重新出现。"""
        calls.append((text,tasks));raise AssertionError('空目录不得调用任务归属模型')
    result=asyncio.run(TaskInterpreter(semantic).interpret(query,directory(0,False)))
    assert result.action=='insert' and result.new_request==query and result.new_request_end==len(query)
    assert result.reason=='empty_directory' and calls==[]


def test_cancel_order_and_quoted_cancel_are_not_exact_task_cancel():
    """控制关键词不能子串/前缀匹配；投诉正文必须走语义，保留原句。"""
    calls=[]
    async def semantic(query,tasks):
        calls.append(query);return decision(query,'continue','task-0',3)
    for query in ['取消订单','商家说取消了','投诉内容是“取消不退款”']:
        result=asyncio.run(TaskInterpreter(semantic).interpret(query,directory(),waiting_field='description'))
        assert result.action=='continue'
    assert len(calls)==3


@pytest.mark.parametrize('change',['missing_second','same_candidate','nan','low','margin','old_version','foreign','span','rewrite'])
def test_invalid_semantics_only_clarifies(change):
    """缺候选、重复、非有限分数、阈值/差值、旧任务和伪造原文均不得改状态或填槽。"""
    query='😀先查营业时间';raw=decision(query)
    if change=='missing_second':raw['candidates'].pop()
    elif change=='same_candidate':raw['candidates'][1]=copy.deepcopy(raw['candidates'][0])
    elif change=='nan':raw['candidates'][0]['score']=float('nan')
    elif change=='low':raw['candidates'][0]['score']=0.89
    elif change=='margin':raw['candidates'][1]['score']=0.9
    elif change in {'old_version','foreign'}:
        raw=decision(query,'continue','task-0' if change=='old_version' else 'foreign-task',2 if change=='old_version' else 3)
    elif change=='span':raw['newRequestSpan']['end']=len(query)+1
    elif change=='rewrite':raw['newRequest']='模型改写的新请求'
    async def semantic(*args):return raw
    assert (asyncio.run(TaskInterpreter(semantic).interpret(query,directory()))).action=='clarify'


def test_unicode_span_uses_codepoints_and_never_model_rewrite():
    """emoji按一个Unicode码点计数；服务端自己截取，不能用UTF-16偏移或模型新句替代。"""
    query='😀先查营业时间，然后回来';raw=decision(query)
    raw['newRequestSpan']=dict(kind='text_span',start=1,end=7)
    async def semantic(*args):return raw
    result=asyncio.run(TaskInterpreter(semantic).interpret(query,directory()))
    assert result.action=='insert' and result.new_request==query[1:7]


DEV=yaml.safe_load((Path(__file__).resolve().parent/'fixtures/task-lifecycle/ownership-dev-r2.yaml').read_text(encoding='utf-8'))


@pytest.mark.parametrize('case',DEV['cases'],ids=[row['id'] for row in DEV['cases']])
def test_frozen_development_corpus_component(case):
    """冻结60条开发金标仅测组件路由；语义响应为明确替身，未在线测量。"""
    group=case['group'];tasks=directory(2 if group=='paused_many' else 1 if group=='paused' else 0,current=group not in {'paused','paused_many'})
    action=case['expected'];target='task-0' if action in {'continue','pause','cancel'} else 'task-1' if action=='resume' else None
    async def semantic(query,current):return decision(query,action,target,3 if target else None)
    result=asyncio.run(TaskInterpreter(semantic).interpret(case['query'],tasks,waiting_field='reason'))
    assert result.action==action
    assert result.target_task_id==target


def test_model_exception_logs_safe_type_without_private_details(caplog):
    """模型失联仍只澄清，并记录可定位类别；异常正文和用户输入不得进入日志。"""
    async def semantic(*args):
        raise TimeoutError('private-token-in-exception')
    with caplog.at_level('WARNING',logger='conversation.task_interpreter'):
        result=asyncio.run(TaskInterpreter(semantic).interpret('保密修订请求',directory()))
    assert result.action=='clarify' and result.reason=='semantic_unavailable'
    assert 'type=TimeoutError' in caplog.text,'模型异常必须留下脱敏类别以定位真实链路失败'
    assert 'task-0' in caplog.text
    assert 'private-token-in-exception' not in caplog.text and '保密修订请求' not in caplog.text


@pytest.mark.parametrize('query',['暂停','取消','额外正文请处理'])
def test_invalid_button_never_falls_back_to_text_or_model(query):
    """S09真实发现：外部按钮配短文不能回退成操作本人当前任务，任何文字都先拒绝无效按钮。"""
    calls=[]
    async def semantic(text,tasks):
        calls.append(text);return decision(text,'pause','task-0',3)
    button=dict(taskId='foreign-task',taskVersion=3,action='pause')
    result=asyncio.run(TaskInterpreter(semantic).interpret(query,directory(),verified_button=button))
    assert result.action=='clarify' and result.reason=='stale_button','无效按钮不得回退改动当前任务'
    assert calls==[],'非法引用不能进入模型重新绑定其他任务'
