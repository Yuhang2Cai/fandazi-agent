"""新上下文启用后的2.0兼容回归：检查原业务与授权边界，不访问模型、数据库或网络。

分类、工具采用现有离线边界，实际运行RunEngine；不能用这些结果替代真实网关补验。
"""
import asyncio
import copy

import pytest
from fastapi import HTTPException

from service.engine import RunEngine
from service.models import RunRequest
from tests.test_agent_service_api import Classifier, MemoryStore
from tests.test_agent_service_reads import SlotExtractor, DEAL_ID
from tests.test_purchase_workflow import PurchaseTools


class LocalClassifier(Classifier):
    """模拟已审核整句本地命中；接受新分类接口，但本地命中不读取上下文供应器。"""
    def decide(self,query,trace_id,**options):
        """保持原合成类别；来源缺失应由真实工作流显露，而不是夹具签名错误。"""
        return super().decide(query,trace_id)


def enabled_engine(*, purchase=False):
    """构造已启用新上下文的共享引擎；旧请求不得访问只属于新协议的来源账本。"""
    store=MemoryStore()
    slots={'operation':'purchase','dealId':DEAL_ID,'quantity':2} if purchase else {'operation':'query'}
    tools=PurchaseTools() if purchase else EmptyOrders()
    engine=RunEngine(LocalClassifier('group_buy_order'),SlotExtractor(slots),tools,store,
        conversation_store=object(),context_settings={'synthetic_test':True},intent_policy=object())
    return engine,store,tools


class EmptyOrders:
    """只允许本人空订单读取；额外工具立即失败，防止兼容分支扩大业务副作用。"""
    def __init__(self):
        """记录实际工具名，不伪造确认或用户身份。"""
        self.calls=[]

    async def invoke(self,name,payload,request,task_id,action_version=1):
        """返回契约要求的空订单包装；写工具或其他对象查询不属于本场景。"""
        assert name=='list_user_orders'
        self.calls.append(name)
        return {'orders':[]}


def request(**changes):
    """固定旧协议身份，按场景显式改变字段，不从状态库猜测请求归属。"""
    values=dict(schemaVersion='2.0',userId='test-owner',sessionId='test-session',runId='test-run',
        traceId='test-trace',query='查询我的团购订单',context={})
    values.update(changes)
    return RunRequest.model_validate(values)


async def execute(engine,req):
    """收集真实状态机公开事件，保留终态及确认断言所需信息。"""
    events=[]
    async def emit(kind,payload,status='running'):
        """复制事件以防后续状态修改掩盖旧确认字段。"""
        events.append((kind,copy.deepcopy(payload),status))
    await engine.execute(req,emit)
    return events


def test_legacy_order_query_remains_available_when_new_context_is_enabled():
    """旧协议缺新来源是正常兼容输入；不能永久要求它提供协议禁止的来源字段。"""
    engine,store,tools=enabled_engine()
    events=asyncio.run(execute(engine,request()))
    assert events[-1][2]=='succeeded'
    assert tools.calls==['list_user_orders']
    assert store.load('test-run')['contextProtocolVersion']=='2.0'
    assert engine.context_settings=={'synthetic_test':True}


def test_legacy_pending_purchase_keeps_separate_confirmations_after_enablement():
    """原等待任务仍可按2.0恢复；建单确认不得支付，第二次支付确认后原键重复也不写。"""
    engine,store,tools=enabled_engine(purchase=True)
    first=asyncio.run(execute(engine,request(query='购买套餐')))
    assert first[-1][0]=='confirmation_required'
    second=asyncio.run(execute(engine,request(query='确认创建团购订单',context={'confirmationAccepted':True})))
    assert second[-1][1]['summary']['action']=='pay_mock_order'
    assert [x[0] for x in tools.calls].count('pay_mock_order')==0
    third=asyncio.run(execute(engine,request(query='确认模拟支付',context={'confirmationAccepted':True})))
    assert third[-1][2]=='succeeded'
    asyncio.run(execute(engine,request(query='确认模拟支付',context={'confirmationAccepted':True})))
    assert [x[0] for x in tools.calls].count('create_group_buy_order')==1
    assert [x[0] for x in tools.calls].count('pay_mock_order')==1


@pytest.mark.parametrize('changes,code',[({'userId':'other'},403),({'sessionId':'other'},403),({'contextProtocolVersion':'2.1'},409)])
def test_legacy_compatibility_never_bypasses_owner_session_or_version(changes,code):
    """兼容只能改变执行配置，不能将其他归属或新协议检查点降级执行。"""
    engine,store,tools=enabled_engine()
    state=dict(userId='test-owner',sessionId='test-session',intentSchemaVersion='2.0',
        contextProtocolVersion='2.0',runId='test-run',status='waiting_input')
    state.update(changes);store.save(state)
    with pytest.raises(HTTPException) as caught:asyncio.run(execute(engine,request()))
    assert caught.value.status_code==code and not tools.calls


@pytest.mark.parametrize('version',['2.1','2.2','2.3'])
def test_new_protocols_keep_original_context_and_task_dispatch(monkeypatch,version):
    """新协议仍使用同一完整引擎/任务协调器，不因旧兼容入口关闭新来源与栅栏。"""
    engine,_,_=enabled_engine();seen=[]
    async def workflow(owner,req,emit):
        """仅记录调度边界；具体业务由现有新协议回归验证。"""
        seen.append((owner,req.schema_version,owner.context_settings))
    class Runtime:
        """限定捕获新任务委托，不提供任何业务或权限替代结果。"""
        async def execute(self,owner,req,emit):
            """记录原引擎是否完整传入任务执行入口。"""
            await workflow(owner,req,emit)
    monkeypatch.setattr(RunEngine,'_execute_workflow',workflow)
    engine.task_runtime=Runtime()
    asyncio.run(execute(engine,request(schemaVersion=version)))
    assert seen==[(engine,version,{'synthetic_test':True})]


def test_legacy_request_view_shares_lock_but_never_mutates_global_context(monkeypatch):
    """旧请求挂起时新请求必须仍看到完整上下文；同run互斥锁和连接资源保持共享。"""
    engine,_,_=enabled_engine();seen=[]
    async def scenario():
        """用事件精确重叠两个协议调用，不使用时间等待制造竞态。"""
        entered=asyncio.Event();release=asyncio.Event()
        async def workflow(owner,req,emit):
            """在旧请求停点核共享锁、协议隔离与父对象未变。"""
            seen.append(owner)
            if req.schema_version=='2.0':
                assert owner.context_settings is None and owner.locks is engine.locks
                assert owner.tools is engine.tools and owner.store is engine.store
                entered.set();await release.wait()
            else:
                assert owner is engine and owner.context_settings=={'synthetic_test':True}
                release.set()
        monkeypatch.setattr(RunEngine,'_execute_workflow',workflow)
        old=asyncio.create_task(execute(engine,request()))
        await asyncio.wait_for(entered.wait(),2)
        await execute(engine,request(schemaVersion='2.1',runId='another-run'))
        await old
    asyncio.run(scenario())
    assert len(seen)==2 and engine.context_settings=={'synthetic_test':True}
