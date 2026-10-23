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
