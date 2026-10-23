"""批次微基准的行为边界：真实调用、预热隔离、异常保留及原始证据可重算。"""
from copy import deepcopy
import importlib
import importlib.util
import threading
import pytest


def api():
    """用指定缺功能断言建立红测，禁止导入错误冒充行为失败。"""
    assert importlib.util.find_spec('tests.ag06_performance.microbenchmark') is not None,'缺少保留单次证据的批次测量器'
    return importlib.import_module('tests.ag06_performance.microbenchmark')


def test_actual_calls_and_warmups_have_separate_denominators():
    """少调用一次、复制结果或把预热混入正式均会破坏实际调用数和两个原始分母。"""
    module=api();calls=[]
    result=module.measure_micro_operation(lambda:calls.append(True),warmup=1,samples=2,concurrency=1,iterations=3)
    assert len(calls)==9
    assert len(result['warmup_batches'])==1 and len(result['sample_batches'])==2
    assert sum(len(row['operation_ms']) for row in result['sample_batches'])==6
    assert result['errors']==[]
    summary=module.validate_micro_result(result,warmup=1,samples=2,iterations=3)
    assert summary['individual_count']==6


def test_operation_error_preserves_partial_batch_without_retry():
    """第三次真实调用抛错时，只保留前两次成功值及错误位置，不能补跑凑齐1000。"""
    module=api();calls=[]
    def operation():
        """以明确的第三次失败验证执行器不会自动重试。"""
        calls.append(True)
        if len(calls)==3:raise ValueError('合成失败，不写入证据正文')
    result=module.measure_micro_operation(operation,warmup=0,samples=1,concurrency=1,iterations=5)
    assert len(calls)==3 and len(result['sample_batches'][0]['operation_ms'])==2
    assert result['errors'][0]['iteration']==2 and result['errors'][0]['type']=='ValueError'
    assert '合成失败' not in str(result)
    with pytest.raises(ValueError):module.validate_micro_result(result,warmup=0,samples=1,iterations=5)


@pytest.mark.parametrize('concurrency',[1,5,20])
def test_workers_execute_real_operations_concurrently(concurrency):
    """屏障必须由全部指定工位共同到达，防止把C5/C20静默串行为C1。"""
    module=api();barrier=threading.Barrier(concurrency);identities=set();lock=threading.Lock()
    def operation():
        """每个工位真实进入屏障；有限超时把死锁表示成测量错误而非无限等待。"""
        with lock:identities.add(threading.get_ident())
        barrier.wait(timeout=10)
    result=module.measure_micro_operation(operation,warmup=0,samples=concurrency,concurrency=concurrency,iterations=1)
    assert result['errors']==[] and len(identities)==concurrency


def fixture():
    """手算的原始计时：两正式批各3次，均摊P95为2ms，单次P95为3ms。"""
    return {'measurement_kind':'projection-microbatch-r2','inner_iterations':3,'errors':[],
        'warmup_batches':[{'batch_index':0,'wall_ms':30000.0,'operation_ms':[9000.0]*3,'completed_iterations':3}],
        'sample_batches':[
            {'batch_index':0,'wall_ms':6.0,'operation_ms':[1.0,2.0,3.0],'completed_iterations':3},
            {'batch_index':1,'wall_ms':3.0,'operation_ms':[1.0,1.0,1.0],'completed_iterations':3}]}


def test_individual_tail_is_not_replaced_by_batch_average_or_warmup():
    """真实单次P95与批次均摊P95不同，巨慢预热也不得进入正式统计。"""
    summary=api().validate_micro_result(fixture(),warmup=1,samples=2,iterations=3)
    assert summary['batch_amortized_p95_ms']==2.0
    assert summary['individual_p95_ms']==3.0
    assert summary['individual_maximum_ms']==3.0


@pytest.mark.parametrize('damage',['missing_batch','missing_call','duplicate','nan','negative','bool','wall','summary'])
def test_incomplete_or_forged_raw_evidence_is_rejected(damage):
    """每个反例对应一种会掩盖慢调用或伪造正式分母的证据损坏。"""
    data=deepcopy(fixture())
    if damage=='missing_batch':data['sample_batches'].pop()
    elif damage=='missing_call':data['sample_batches'][0]['operation_ms'].pop()
    elif damage=='duplicate':data['sample_batches'][1]['batch_index']=0
    elif damage=='nan':data['sample_batches'][0]['operation_ms'][0]=float('nan')
    elif damage=='negative':data['sample_batches'][0]['operation_ms'][0]=-1
    elif damage=='bool':data['sample_batches'][0]['operation_ms'][0]=True
    elif damage=='wall':data['sample_batches'][0]['wall_ms']=1
    else:data['individual_p95_ms']=0.001
    with pytest.raises(ValueError):api().validate_micro_result(data,warmup=1,samples=2,iterations=3)


@pytest.mark.parametrize('kwargs',[{'iterations':0},{'samples':0},{'concurrency':False},{'warmup':-1}])
def test_invalid_parameters_fail_before_target_call(kwargs):
    """非法输入不能执行目标，也不能生成空样本通过。"""
    options={'warmup':1,'samples':1,'concurrency':1,'iterations':1};options.update(kwargs)
    calls=[]
    with pytest.raises(ValueError):api().measure_micro_operation(lambda:calls.append(True),**options)
    assert calls==[]
