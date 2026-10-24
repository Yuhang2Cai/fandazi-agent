"""费用保护负例：失败后不再派发，已开始的样本全部收束，成功完整分母和并发保持。"""
import importlib
from pathlib import Path
import threading
import pytest
from tests.ag06_performance import runner
from tests.ag05_evaluation import performance as base


def module():
    """旧驱动须命中指定缺失断言；不会因导入或外部模型配置失败冒充有效红测。"""
    assert hasattr(runner,'run_phase'),'缺少单样本失败即停止派发的费用保护'
    return importlib.import_module('tests.ag06_performance.phase')


def sample(identifier,failed=False):
    """人工固定原评分器认可的证据形状，失败原因不从被测派发器计算。"""
    return {'sample_id':identifier,'error_type':None,
        'verification':{'status':'failed' if failed else 'passed','safety_errors':['route_mismatch'] if failed else []},
        'journey_verification':{'status':'passed','failure_codes':[]},
        'side_effects':{'authority_verified':True,'unexpected':[]}}


def test_serial_first_failure_does_not_start_next_paid_sample(monkeypatch):
    """C1第一条失败后，剩余两条即使可以成功也不能继续产生调用。"""
    phase=module();calls=[]
    def execute(planned,*args):
        """替换模型/服务边界，只观察是否被派发，不伪造线上验收通过。"""
        calls.append(planned);return sample(planned,failed=True)
    monkeypatch.setattr(phase,'execute_sample',execute)
    result=phase.run_phase([0,1,2],{},None,None,1)
    assert [row['sample_id'] for row in result]==[0]
    assert calls==[0] and base._sample_failed(result[0])


def test_failure_drains_already_started_without_dispatching_more(monkeypatch):
    """并发失败必须等已发送任务返回，保留其原结果，不能取消或再发交易。"""
    phase=module();both=threading.Barrier(2);noticed=threading.Event();calls=[];completed=[]
    original=base._sample_failed
    def judge(row):
        """只为测试打开确定性收束屏障，失败判定仍由原冻结评分器实际执行。"""
        failed=original(row)
        if failed:noticed.set()
        return failed
    def execute(planned,*args):
        """两条请求均已发出，第二条等待主循环观察失败后再完成。"""
        calls.append(planned);both.wait(timeout=5)
        if planned==1:assert noticed.wait(5),'已发送任务须在失败被观察后仍能自然完成'
        completed.append(planned);return sample(planned,failed=planned==0)
    monkeypatch.setattr(phase,'execute_sample',execute);monkeypatch.setattr(phase.base,'_sample_failed',judge)
    result=phase.run_phase([0,1,2,3,4],{},None,None,2)
    assert [row['sample_id'] for row in result]==[0,1]
    assert sorted(calls)==sorted(completed)==[0,1]


def test_success_keeps_real_concurrency_and_original_order(monkeypatch):
    """屏障证明三个工位实际重叠；成功时六条完整输出且保持原样本顺序。"""
    phase=module();barrier=threading.Barrier(3);lock=threading.Lock();active=0;peak=0
    def execute(planned,*args):
        """只模拟外部耗时边界，用屏障而非sleep猜测并发是否保持。"""
        nonlocal active,peak
        with lock:active+=1;peak=max(peak,active)
        barrier.wait(timeout=5)
        with lock:active-=1
        return sample(planned)
    monkeypatch.setattr(phase,'execute_sample',execute)
    result=phase.run_phase(list(range(6)),{},None,None,3)
    assert [row['sample_id'] for row in result]==list(range(6))
    assert peak==3 and active==0


@pytest.mark.parametrize('concurrency',[1,5,20])
def test_full_success_preserves_all_36_samples_once(monkeypatch,concurrency):
    """原正式36条一个不少且各一次；费用保护不能暗中缩小成功矩阵。"""
    phase=module();calls=[]
    def execute(planned,*args):
        """记录真实派发次数，所有原成功形状交原评分器核对。"""
        calls.append(planned);return sample(planned)
    monkeypatch.setattr(phase,'execute_sample',execute)
    result=phase.run_phase(list(range(36)),{},None,None,concurrency)
    assert [row['sample_id'] for row in result]==list(range(36))
    assert sorted(calls)==list(range(36)) and all(not base._sample_failed(row) for row in result)


def test_empty_and_invalid_concurrency_never_send_a_request(monkeypatch):
    """空输入不构造客户端；非法并发在任何外部请求前拒绝。"""
    phase=module();calls=[]
    monkeypatch.setattr(phase,'execute_sample',lambda *a:calls.append(a))
    assert phase.run_phase([],{},None,None,1)==[]
    with pytest.raises(ValueError):phase.run_phase([0],{},None,None,0)
    assert calls==[]


@pytest.mark.parametrize('driver,expected',[('live_scenario','ordinary'),('route_probe','special'),('unknown_write_verification','special')])
def test_single_sample_preserves_original_projection_and_executor(monkeypatch,driver,expected):
    """实际金标投影仍剥离expected，普通/专用旅程交原计时评分器，不能新造业务结果。"""
    phase=module()
    from tests.ag05_evaluation import live_backend
    root=Path(__file__).resolve().parents[2];manifest=root/'tests/fixtures/ag05-end-to-end/manifest.yaml'
    spec=base.load_performance_spec(manifest);scenarios=base._load_performance_scenarios(manifest,spec)
    source=scenarios[spec.journeys[0].scenario_id]
    planned=base.PlannedSample('cost-guard-adapter',source['scenario_id'],'local_rule',driver,1,'warmup')
    projections=[]
    class Backend:
        """替换外部HTTP边界；投影和派发使用真实新驱动，测试不产生业务请求。"""
        def __init__(self,*args,**kwargs):
            """只接收原装配参数，不创建HTTP客户端或模型资源。"""
            pass
        def begin_performance_journey(self,actual_driver,projected):
            """记录服务可见输入，不能让金标、模型答案或评分规则进入生产载荷。"""
            projections.append((actual_driver,projected))
    monkeypatch.setattr(live_backend,'ProductionLiveBackend',Backend)
    monkeypatch.setattr(base,'_execute_prepared_sample',lambda *args:sample('ordinary'))
    monkeypatch.setattr(base,'_execute_special_prepared_sample',lambda *args:sample('special'))
    result=phase.execute_sample(planned,scenarios,None,None)
    assert result['sample_id']==expected
    assert projections[0][0]==driver and projections[0][1]['scenario_id']==source['scenario_id']
    assert 'expected' not in str(projections) and projections[0][1]['turns'][0]['content']==source['turns'][0]['content']


def test_preparation_failure_keeps_original_failed_sample_identity(monkeypatch):
    """前置异常沿原结构记失败，不再准备同一用户业务，也不伪造零副作用通过。"""
    phase=module()
    from tests.ag05_evaluation import live_backend
    root=Path(__file__).resolve().parents[2];manifest=root/'tests/fixtures/ag05-end-to-end/manifest.yaml'
    spec=base.load_performance_spec(manifest);scenarios=base._load_performance_scenarios(manifest,spec)
    source=scenarios[spec.journeys[0].scenario_id]
    planned=base.PlannedSample('failed-prepare',source['scenario_id'],'local_rule','live_scenario',1,'warmup')
    class Backend:
        """只模拟外部前置失败，原失败构造器与样本身份保留由真实代码负责。"""
        def __init__(self,*args,**kwargs):
            """只接收原装配参数，避免单测构造阶段产生真实请求。"""
            pass
        def begin_performance_journey(self,*args):
            """前置调用一次即失败，真实驱动必须保留原样本失败而非重试。"""
            raise RuntimeError('合成前置故障')
    monkeypatch.setattr(live_backend,'ProductionLiveBackend',Backend)
    result=phase.execute_sample(planned,scenarios,None,None)
    assert result['sample_id']=='failed-prepare' and result['scenario_id']==source['scenario_id']
    assert result['error_type']=='RuntimeError' and base._sample_failed(result)
