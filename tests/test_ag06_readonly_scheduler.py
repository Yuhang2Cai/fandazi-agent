"""AG06只读金标：用屏障证明限额/公平/取消和稳定应用，不靠sleep估计网络是否重叠。"""
import asyncio
import importlib
import importlib.util
import inspect

import pytest

from service.engine import RunEngine
from service.models import ToolFailure
from tests.test_agent_service_api import MemoryStore
from tests.test_spring_tool_client import run_request,tool_case


def scheduler_api():
    """明确断言缺少调度能力，不将导入错误当红测。"""
    assert importlib.util.find_spec('service.readonly_scheduler') is not None,'缺少有界只读网络调度器'
    return importlib.import_module('service.readonly_scheduler')


def test_per_run_and_global_network_limits_overlap_and_return_all_permits():
    """A最多2、全局3；A第三个等候不能挡住B的可用名额，结束后所有计数归零。"""
    api=scheduler_api()
    async def scenario():
        scheduler=api.ReadonlyScheduler(per_run_limit=2,global_limit=3)
        entered=asyncio.Event();release=asyncio.Event();active={};peak={};total=0;global_peak=0
        async def operation(run,index):
            """只有真正进入网络操作才计数，屏障保持三路在途直至外部释放。"""
            nonlocal total,global_peak
            active[run]=active.get(run,0)+1;total+=1
            peak[run]=max(peak.get(run,0),active[run]);global_peak=max(global_peak,total)
            if total==3:entered.set()
            try:await release.wait();return (run,index)
            finally:active[run]-=1;total-=1
        tasks=[asyncio.create_task(scheduler.run(run,lambda run=run,index=index:operation(run,index))) for run,index in [('a',1),('a',2),('a',3),('b',1),('b',2)]]
        try:
            await asyncio.wait_for(entered.wait(),1)
            assert global_peak==3 and peak=={'a':2,'b':1}
            release.set();assert len(await asyncio.gather(*tasks))==5
            assert scheduler.stats['active']==scheduler.stats['waiting']==scheduler.stats['active_runs']==0
        finally:release.set();await asyncio.gather(*tasks,return_exceptions=True);await scheduler.aclose()
    asyncio.run(scenario())


def test_waiting_capacity_timeout_and_cancel_do_not_start_rejected_operations():
    """全局1占用时只容2等候，超量/排队超时/取消不得偷偷发网络或泄漏许可。"""
    api=scheduler_api()
    async def scenario():
        scheduler=api.ReadonlyScheduler(per_run_limit=1,global_limit=1,max_waiters=2,queue_timeout=.03)
        started=asyncio.Event();release=asyncio.Event();calls=[]
        async def hold():
            """首调用精确占用唯一网络名额。"""
            calls.append('active');started.set();await release.wait();return True
        async def unwanted():
            """该操作不应开始，调用次数是防假成功的业务边界证据。"""
            calls.append('unexpected')
        first=asyncio.create_task(scheduler.run('a',hold));await started.wait()
        queued=[asyncio.create_task(scheduler.run('a',unwanted)) for _ in range(2)]
        await asyncio.sleep(0)
        assert scheduler.stats['waiting']==2
        try:
            with pytest.raises(api.ReadonlyRejected,match='queue_full'):await scheduler.run('b',unwanted)
            queued[0].cancel()
            with pytest.raises(asyncio.CancelledError):await queued[0]
            with pytest.raises(api.ReadonlyRejected,match='queue_timeout'):await queued[1]
            assert scheduler.stats['waiting']==0 and calls==['active']
            release.set();assert await first is True
        finally:release.set();await asyncio.gather(first,*queued,return_exceptions=True);await scheduler.aclose()
    asyncio.run(scenario())


def test_cancel_active_and_close_pending_releases_resources_without_replay():
    """取消真实在途只读要执行finally；关闭同时拒绝排队/新调用，不能产生第二次操作。"""
    api=scheduler_api()
    async def scenario():
        scheduler=api.ReadonlyScheduler(per_run_limit=1,global_limit=1)
        entered=asyncio.Event();calls=[];finished=[]
        async def operation():
            """模拟可取消异步HTTP，结束回执由finally产生。"""
            calls.append(1);entered.set()
            try:await asyncio.Event().wait()
            finally:finished.append(1)
        first=asyncio.create_task(scheduler.run('a',operation));await entered.wait()
        waiting=asyncio.create_task(scheduler.run('a',operation));await asyncio.sleep(0)
        await asyncio.wait_for(scheduler.aclose(),1);await scheduler.aclose()
        with pytest.raises(asyncio.CancelledError):await first
        with pytest.raises(api.ReadonlyRejected,match='closed'):await waiting
        with pytest.raises(api.ReadonlyRejected,match='closed'):await scheduler.run('b',operation)
        assert calls==finished==[1] and scheduler.stats['active']==scheduler.stats['waiting']==0
    asyncio.run(scenario())


def test_queue_wait_cannot_exceed_original_remaining_budget():
    """原调用只剩10ms时，不能因为配置5秒而排队延长原预算。"""
    api=scheduler_api()
    async def scenario():
        scheduler=api.ReadonlyScheduler(per_run_limit=1,global_limit=1)
        started=asyncio.Event();release=asyncio.Event()
        async def hold():
            """先占用名额，仅在本例结束释放。"""
            started.set();await release.wait()
        first=asyncio.create_task(scheduler.run('a',hold));await started.wait()
        try:
            with pytest.raises(api.ReadonlyRejected,match='queue_timeout'):await scheduler.run('a',hold,remaining_seconds=.01)
            assert scheduler.stats['waiting']==0
        finally:release.set();await first;await scheduler.aclose()
    asyncio.run(scenario())


def state():
    """固定旧未知写与当前只读槽位，读取成功不能抹掉其他动作的待核查身份。"""
    return {'runId':'isolated-run','userId':'isolated-user','sessionId':'isolated-session','intent':'deal_recommendation',
        'phase':'initial','status':'running','slots':{},'inFlightWrite':'original-write','uncertain':True}


def test_successful_read_never_clears_another_unknown_write_marker():
    """原实现无条件pop会丢原写键；真实_call读取成功后必须仍保持待核查，不进入重发。"""
    payload,data=tool_case('query_faq')
    class Tools:
        """固定只读返回，写工具在该场景不可达。"""
        async def invoke(self,name,arguments,request,task_id,action_version):return data
    async def scenario():
        engine=RunEngine(None,None,Tools(),MemoryStore());snapshot=state()
        async def emit(*args):pass
        assert await engine._call(snapshot,run_request(),emit,'query_faq',payload,'查询帮助')==data
        assert snapshot.get('inFlightWrite')=='original-write' and snapshot['uncertain'] is True,'成功读取删除了其他动作的未知写标记'
    asyncio.run(scenario())


def test_reverse_network_completion_applies_in_input_order_with_private_requests():
    """三路真实调用边界反序完成，progress成功/结果顺序仍是输入序，网络不能改共享request。"""
    api=scheduler_api()
    assert 'readonly_scheduler' in inspect.signature(RunEngine).parameters,'引擎尚未接入服务级只读资源'
    async def scenario():
        scheduler=api.ReadonlyScheduler();entered=asyncio.Event();release=[asyncio.Event() for _ in range(3)];done=[asyncio.Event() for _ in range(3)]
        started=[];finished=[];requests=[];events=[]
        class Tools:
            """只在网络阶段修改自己的请求副本，反向释放响应以暴露共享对象竞争。"""
            async def invoke(self,name,payload,request,task_id,version):
                index=int(task_id[1:]);started.append(index);requests.append(request)
                request.context['network-private']=index
                if len(started)==3:entered.set()
                await release[index].wait();finished.append(index);done[index].set()
                return {'deals':[],'index':index}
        engine=RunEngine(None,None,Tools(),MemoryStore(),readonly_scheduler=scheduler)
        assert hasattr(engine,'read_many'),'缺少网络并发/结果串行的分离入口'
        request=run_request();snapshot=state()
        async def emit(kind,payload,**kwargs):events.append((kind,payload))
        calls=[{'name':'list_deal_packages','payload':{'storeId':'s'+str(i)},'label':'查询套餐','task_id':'n'+str(i)} for i in range(3)]
        pending=asyncio.create_task(engine.read_many(snapshot,request,emit,calls))
        try:
            await asyncio.wait_for(entered.wait(),1)
            for index in [2,1,0]:release[index].set();await done[index].wait()
            results=await pending
            assert finished==[2,1,0] and [row.result['index'] for row in results]==[0,1,2]
            assert [payload['stepId'] for kind,payload in events if kind=='progress' and payload['stepStatus']=='succeeded']==['n0','n1','n2']
            assert 'network-private' not in request.context and len({id(r) for r in requests})==3
            assert snapshot['inFlightWrite']=='original-write' and scheduler.stats['active']==0
        finally:
            for event in release:event.set()
            await asyncio.gather(pending,return_exceptions=True);await scheduler.aclose()
    asyncio.run(scenario())


def test_read_batch_rejects_preview_or_write_before_any_network():
    """risk=WRITE_PREVIEW也不属于普通读取，不能为提速并发报价/准备或写入。"""
    api=scheduler_api()
    assert 'readonly_scheduler' in inspect.signature(RunEngine).parameters
    async def scenario():
        scheduler=api.ReadonlyScheduler();calls=[]
        class Tools:
            """任何调用都代表本例越权，记录后立即失败。"""
            async def invoke(self,*args):calls.append(args);raise AssertionError('写操作进入只读批次')
        engine=RunEngine(None,None,Tools(),MemoryStore(),readonly_scheduler=scheduler)
        async def emit(*args):pass
        try:
            with pytest.raises(ToolFailure):await engine.read_many(state(),run_request(),emit,[{'name':'create_purchase_quote','payload':{},'label':'错误读取'}])
            assert calls==[] and scheduler.stats['active']==0
        finally:await scheduler.aclose()
    asyncio.run(scenario())


def test_dag_read_layer_uses_batch_boundary_in_original_plan_order():
    """有生产批次能力时不并发调用会改共享状态的invoke_task，通用Registry仍保留原行为。"""
    from dag.models import DAGTaskResult
    from dag.executor import DAGExecutor
    from dag.tool_registry import ToolRegistry
    from tests.test_dag_executor import _plan,_task
    called=[]
    class Registry(ToolRegistry):
        """只允许网络/应用分离入口，读取不应回退到旧完整工作流gather。"""
        read_batches_enabled=True
        async def invoke_read_batch(self,entries,*,timeout_seconds):
            """接收已解析引用的原顺序，返回每节点真实处理结果结构。"""
            called.extend(task for task,name,arguments in entries)
            return {task:DAGTaskResult(task,'completed',output=[]) for task,name,arguments in entries}
        async def invoke_task(self,*args):raise AssertionError('绕过只读批次边界')
    result=asyncio.run(DAGExecutor().execute(_plan(_task('second'),_task('first')),Registry()))
    assert result.status=='completed' and called==['second','first']


def test_production_owner_shares_bounded_scheduler_and_supports_serial_rollback(tmp_path):
    """生产只创建一个服务级调度器；可信开关关闭时真正返回串行路径，不能各run自建全局限额。"""
    import json
    from service.runtime_resources import RuntimeResources,load_resource_settings
    settings=load_resource_settings()
    assert settings.get('readonly')=={'enabled':True,'per_run_limit':3,'global_limit':16,'max_waiters':64,'queue_timeout_seconds':5},'只读受信部署参数未固定'
    async def scenario():
        owner=RuntimeResources('http://127.0.0.1:1')
        try:assert owner.readonly is owner.readonly
        finally:await owner.aclose()
        settings['readonly']['enabled']=False
        path=tmp_path/'serial.json';path.write_text(json.dumps(settings),encoding='utf-8')
        disabled=RuntimeResources('http://127.0.0.1:1',settings_path=path)
        try:assert disabled.readonly is None
        finally:await disabled.aclose()
    asyncio.run(scenario())


def test_serial_rollback_still_obeys_original_dag_timeout():
    """关闭并发只改变调度方式，不能丢掉DAG原单调期限，让一个不返回的HTTP无限等待。"""
    async def scenario():
        entered=asyncio.Event();finished=asyncio.Event()
        class Tools:
            """模拟原网络阶段卡住，取消必须实际运行finally。"""
            async def invoke(self,*args):
                entered.set()
                try:await asyncio.Event().wait()
                finally:finished.set()
        engine=RunEngine(None,None,Tools(),MemoryStore())
        assert hasattr(engine,'read_many')
        async def emit(*args):pass
        try:
            rows=await asyncio.wait_for(engine.read_many(state(),run_request(),emit,
                [{'name':'list_deal_packages','payload':{'storeId':'s'},'label':'读取'}],timeout_seconds=.01),.2)
        except asyncio.TimeoutError:pytest.fail('串行回退丢失原DAG期限')
        assert isinstance(rows[0].error,TimeoutError) and entered.is_set() and finished.is_set()
    asyncio.run(scenario())


def test_spring_dag_saves_prior_success_before_applying_next_result():
    """两次网络反序完成，DAG按计划序应用；第二节点成功事件前第一节点已真实进入检查点。"""
    from service.dag_runtime import SpringDagRegistry
    from dag.executor import DAGExecutor
    from tests.test_dag_executor import _plan,_task
    payload,data=tool_case('query_faq')
    async def scenario():
        scheduler=scheduler_api().ReadonlyScheduler();entered=asyncio.Event();release={'b':asyncio.Event(),'a':asyncio.Event()};done={'b':asyncio.Event(),'a':asyncio.Event()}
        started=[];applied=[];store=MemoryStore();snapshot=state();snapshot['completedTasks']={}
        class Tools:
            """网络只返回本例固定合法FAQ，先返回后计划节点a以检验应用屏障。"""
            async def invoke(self,name,arguments,request,task_id,version):
                started.append(task_id)
                if len(started)==2:entered.set()
                await release[task_id].wait();done[task_id].set();return data
        engine=RunEngine(None,None,Tools(),store,readonly_scheduler=scheduler)
        async def emit(kind,body,**kwargs):
            """把节点成功的实际事件作为检查点核对边界，不从最终汇总反推保存时机。"""
            if kind=='progress' and body['stepStatus']=='succeeded':
                if body['stepId']=='a':assert store.load(snapshot['runId'])['completedTasks'].get('b')==data,'成功节点保存被延迟到批末'
                applied.append(body['stepId'])
        registry=SpringDagRegistry(engine,snapshot,run_request(),emit)
        plan=_plan(_task('b','query_faq',payload),_task('a','query_faq',payload))
        pending=asyncio.create_task(DAGExecutor().execute(plan,registry))
        try:
            await asyncio.wait_for(entered.wait(),1)
            release['a'].set();await done['a'].wait();release['b'].set()
            result=await pending
            assert result.status=='completed' and applied==['b','a']
            assert set(store.load(snapshot['runId'])['completedTasks'])=={'b','a'}
        finally:
            for event in release.values():event.set()
            await asyncio.gather(pending,return_exceptions=True);await scheduler.aclose()
    asyncio.run(scenario())


@pytest.mark.parametrize('field,value',[('enabled','true'),('per_run_limit',True),('per_run_limit',4),('global_limit',17),('max_waiters',65),('queue_timeout_seconds',6)])
def test_readonly_configuration_cannot_raise_frozen_limits(tmp_path,field,value):
    """受信配置也不能扩大r1上限或把字符串/布尔当数值，避免部署误改绕开验收约束。"""
    import json
    from service.runtime_resources import load_resource_settings
    config=load_resource_settings();config['readonly'][field]=value
    path=tmp_path/'invalid.json';path.write_text(json.dumps(config),encoding='utf-8')
    with pytest.raises(ValueError):load_resource_settings(path)
