"""AG06显式返回边界回归：受理协调器必须接受分隔逗号两侧的合法原文切片。

依赖真实TaskInterpreter/TaskInputCoordinator与协议校验；分类和目的解释为明确替身，
仅验证来源、目标/版本和业务原句不变，不冒称实际模型或Spring完成。
"""
import asyncio
import copy
import hashlib
from types import SimpleNamespace

import pytest

from service.task_inputs import TaskInputCoordinator,TaskInputRequest
from tests.test_context_session import settings
from tests.test_task_input_ownership import directory,decision


def interpret(query,end,*,intent='store_info',purpose='query',current=True):
    """提供固定合法候选并保存一次回执；不提供工具接口，防止归属层越权执行业务。"""
    observed=[]
    class Store:
        """仅存本次公开归属，缺省没有旧回执；本测试不修改任务或业务表。"""
        def input_decision(self,*args):return None
        def save_input_decision(self,scope,request_id,fingerprint,result):return copy.deepcopy(result)
    def classify(text,trace,**kwargs):
        """保留实际送分类的完整原文，以断言修复不靠改写业务句获得返回授权。"""
        observed.append(text);return SimpleNamespace(intent=intent)
    async def extract(*args):
        """已冻结用途决定lookup或transaction；模型词面不能替代这道门控。"""
        return {'status':'ready','purpose':purpose}
    async def semantic(text,tasks):
        """模拟模型对逗号归属的两种有效切片；候选仍经真实原句区间校验。"""
        raw=decision(text);raw['newRequestSpan']=dict(kind='text_span',start=0,end=end);return raw
    engine=SimpleNamespace(classifier=SimpleNamespace(decide=classify),extractor=SimpleNamespace(interpret=extract),
        context_settings=settings(),context_resolver=None)
    raw=dict(schemaVersion='2.2',scope=dict(userId='synthetic-return',sessionId='return-session',conversationEpoch='epoch'),
        requestId='return-boundary',query=query,directory=directory(current=current))
    result=asyncio.run(TaskInputCoordinator(engine,Store(),semantic).interpret(TaskInputRequest.model_validate(raw)))
    return result,observed


@pytest.mark.parametrize('suffix',['，查完再继续这个任务','，查完再继续当前任务','，查完再回来继续当前任务'])
@pytest.mark.parametrize('offset',[0,1])
def test_reviewed_return_survives_delimiter_ownership(suffix,offset):
    """逗号在业务切片内或外都要登记同一完整返回子句；原句、目标版本和焦点不得改变。"""
    prefix='先查🌶️门店营业时间';query=prefix+suffix;end=len(prefix)+offset
    result,observed=interpret(query,end)
    assert result['returnTo']==dict(targetTaskId='task-0',targetTaskVersion=3,focusVersion=4,
        sourceStart=len(prefix),sourceEnd=len(query)),'分隔逗号被模型划入业务切片后丢失了用户明确返回'
    assert result['newRequest']==query[:end] and observed==[query[:end]]
    assert result['executionQuerySha256']==hashlib.sha256(query[:end].encode()).hexdigest()


@pytest.mark.parametrize('suffix,offset',[
    (',查完再继续这个任务',1),('，查完再继续这个任务？',1),('，查完再继续',1),
    ('，查完再继续这个任务，随后换一家',1),('，查完再继续这个任务',2)])
def test_nonreviewed_or_partial_return_does_not_gain_permission(suffix,offset):
    """不扩展审核词表，也不能把字词跨界当成单个标点差异；未核完整后缀不能登记返回。"""
    prefix='先查门店营业时间';result,_=interpret(prefix+suffix,len(prefix)+offset)
    assert result['returnTo'] is None


@pytest.mark.parametrize('current,intent,purpose',[
    (False,'store_info','query'),(True,'complaint','prepare_complaint')])
def test_return_still_requires_original_front_and_lookup(current,intent,purpose):
    """没有原前台或新目标是交易时不借后缀取得返回登记，保持原控制权限边界。"""
    prefix='查看当前事项';query=prefix+'，查完再继续这个任务'
    result,_=interpret(query,len(prefix)+1,current=current,intent=intent,purpose=purpose)
    assert result['returnTo'] is None
