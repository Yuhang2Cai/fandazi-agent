"""可控局部驱动契约：只读恢复与真实快照操作分组，不把预热或缺样算正式通过。"""
import importlib
import importlib.util
import pytest

def test_warmup_is_excluded_from_official_distribution():
    """同一真实操作执行2次预热3次正式，只汇总正式3个原始耗时。"""
    assert importlib.util.find_spec("tests.ag06_performance.local") is not None,"缺少AG06局部基准驱动"
    module=importlib.import_module("tests.ag06_performance.local")
    calls=[]
    def operation():
        """执行可观察计算以检查驱动调用边界，不替代在线模型或数据库结论。"""
        calls.append(len(calls))
        return sum(range(11))
    result=module.measure_operation(operation,warmup=2,samples=3,concurrency=1)
    assert calls==[0,1,2,3,4]
    assert len(result["samples_ms"])==3
    assert result["results"]==[55,55,55]
    assert result["errors"]==[]

def test_local_configuration_cannot_silently_reduce_frozen_sample_count():
    """正式局部入口固定10/100三批；负样本数量应显式拒绝，不能得到空列表通过。"""
    assert importlib.util.find_spec("tests.ag06_performance.local") is not None,"缺少AG06局部基准驱动"
    module=importlib.import_module("tests.ag06_performance.local")
    with pytest.raises(ValueError):
        module.measure_operation(lambda:17,warmup=0,samples=0,concurrency=1)


def test_formal_projection_executes_fixed_110000_calls():
    """正式分支不能把1000次配置当作标注；一次投影组必须真实调用110000次。"""
    module=importlib.import_module('tests.ag06_performance.local')
    assert hasattr(module,'measure_projection'),'缺少固定正式微基准入口'
    calls=[]
    result=module.measure_projection(lambda:calls.append(True),concurrency=1,measurement_kind='projection-microbatch-r2')
    assert len(calls)==110000 and result['individual_count']==100000
    assert len(result['warmup_batches'])==10 and len(result['sample_batches'])==100
    assert result['errors']==[]


def worker_fixture():
    """构造可手算的完整六组原始记录，1000单次/批且保留100正式批。"""
    groups=[{'name':f'snapshot:{n}','samples_ms':[1.0]*100,'warmup':10,'errors':[]} for n in (1,4,8)]
    for count in (20,100,500):
        groups.append({'name':f'projection:{count}','measurement_kind':'projection-microbatch-r2',
            'inner_iterations':1000,'errors':[],
            'warmup_batches':[{'batch_index':i,'wall_ms':10.0,'operation_ms':[0.01]*1000,'completed_iterations':1000} for i in range(10)],
            'sample_batches':[{'batch_index':i,'wall_ms':10.0,'operation_ms':[0.01]*1000,'completed_iterations':1000} for i in range(100)]})
    return {'status':'passed','measurement_kind':'projection-microbatch-r2','workloads':groups}


def test_worker_scoring_separates_relative_cost_and_individual_tail():
    """1200ms慢调用占比6%，批均值仍约72ms；绝对指标必须保留1200ms并阻塞。"""
    module=importlib.import_module('tests.ag06_performance.local')
    assert hasattr(module,'summarize_worker'),'缺少分离局部相对和单次绝对指标的校验器'
    worker=worker_fixture()
    for row in worker['workloads'][3]['sample_batches']:
        row['operation_ms']=[1200.0]*60+[0.01]*940;row['wall_ms']=72009.4
    relative,absolute=module.summarize_worker(worker,measurement_kind='projection-microbatch-r2')
    assert relative['projection:20:batch_amortized_p95_ms']==pytest.approx(72.0094)
    assert absolute['projection:20:individual_p95_ms']==1200.0
    assert any(value>1000 for value in absolute.values())


@pytest.mark.parametrize('damage',['missing_group','duplicate','missing_call','wrong_kind'])
def test_worker_cannot_pass_with_missing_or_mixed_measurement_evidence(damage):
    """不能只信worker的passed字符串，也不能用旧单次统计顶替新批次证据。"""
    module=importlib.import_module('tests.ag06_performance.local')
    assert hasattr(module,'summarize_worker'),'缺少完整局部组校验器'
    worker=worker_fixture()
    if damage=='missing_group':worker['workloads'].pop()
    elif damage=='duplicate':worker['workloads'][-1]['name']='projection:100'
    elif damage=='missing_call':worker['workloads'][3]['sample_batches'][0]['operation_ms'].pop()
    else:worker['measurement_kind']='single-call-r1'
    with pytest.raises(ValueError):module.summarize_worker(worker,measurement_kind='projection-microbatch-r2')


@pytest.mark.parametrize('case,expected',[('two_bad',True),('one_bad',False),('boundary',False),('different_concurrency',False),('different_metric',False)])
def test_relative_gate_requires_two_bad_pairs_of_the_same_condition(case,expected):
    """保留10%/两批阻塞，不能跨并发或跨工作负载拼出退化，也不把边界等号判超限。"""
    module=importlib.import_module('tests.ag06_performance.local')
    assert hasattr(module,'has_local_regression'),'缺少可核对的同条件两批退化判定'
    name='projection:100:batch_amortized_p95_ms';pairs={}
    for batch in (1,2,3):
        concurrency=5 if case=='different_concurrency' and batch==2 else 1
        metric='projection:20:batch_amortized_p95_ms' if case=='different_metric' and batch==2 else name
        after=1.2 if batch<=2 else 1.0
        if case=='one_bad' and batch==2:after=1.0
        if case=='boundary':after=1.1
        pairs[('control',concurrency,batch)]={metric:1.0}
        pairs[('candidate',concurrency,batch)]={metric:after}
    assert module.has_local_regression(pairs) is expected
