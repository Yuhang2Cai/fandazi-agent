"""正式格异常时仍须保存前段原样本、资源和两侧观测；替身只验证驱动拒绝假通过。"""
from pathlib import Path
from types import SimpleNamespace
from tests.ag06_performance import runner


def test_failed_cell_preserves_warmups_and_restores_metrics_environment(tmp_path,monkeypatch):
    """正式阶段抛异常不能丢弃已完成预热；必须关闭自有服务并保留当前格失败身份。"""
    assert hasattr(runner,'run_matrix_cell'),'缺少异常安全的逐格检查点'
    from tests.ag05_evaluation import live_backend
    from tests.ag06_performance import trace_artifacts
    closed=[];flags=[]
    # 无实际run的替身仍显式提供本格作用域与只读数据库边界，不能绕过新增完成核查。
    environment=SimpleNamespace(rt=tmp_path,scopes=['a'*64],sql=lambda *a,**k:[],
        processes=[SimpleNamespace(process=SimpleNamespace(poll=lambda:None))])
    class Owner:
        """用无网络服务替身观察驱动资源边界，不产生真实性能通过证据。"""
        def __init__(self,*args,**kwargs):self.environment=environment
        def start(self):
            import os
            flags.append(os.environ.get('AG06_STAGE_METRICS_ENABLED'))
        def close(self):closed.append(True)
    class Monitor:
        """仅记录stop被调用，实际资源采样仍由原生产监视器执行。"""
        def __init__(self,*args):pass
        def start(self):pass
        def stop(self):return [{'actual_monitor_stopped':True}]
    calls=[]
    def phase(rows,*args):
        """预热返回原对象，正式阶段故意失败以验证不覆盖首段证据。"""
        calls.append(rows)
        if len(calls)==2:raise RuntimeError('受控测试失败')
        return [{'sample_id':'warmup-original'}]
    monkeypatch.setattr(live_backend,'ProductionLiveBackend',Owner)
    monkeypatch.setattr(runner,'ResourceMonitor',Monitor)
    monkeypatch.setattr(runner.base,'_run_phase',phase)
    monkeypatch.setattr(runner.base,'_sample_failed',lambda row:False)
    monkeypatch.setattr(trace_artifacts,'collect_trace_summary',lambda *a,**k:{'records':2,'invalid_records':0,'stage_metrics':{'spring.complete':{'count':1}}})
    monkeypatch.setenv('AG06_STAGE_METRICS_ENABLED','original')
    monkeypatch.setenv('AG06_TELEMETRY_PATH','original-trace')
    cell=SimpleNamespace(variant='candidate',concurrency=5,batch=1,warmups=['warmup'],samples=['sample'])
    variant=SimpleNamespace(config_path=tmp_path/'private.json')
    row=runner.run_matrix_cell(cell,variant,{},tmp_path/'result.json','condition',{'agent':'a','phone':'b'})
    assert row['warmups']==[{'sample_id':'warmup-original'}] and row['samples']==[]
    assert row['interruption']=={'type':'RuntimeError'} and row['telemetry']['records']==2
    assert row['resource_observations']==[{'actual_monitor_stopped':True}] and closed==[True] and flags==['true']
    import os
    assert os.environ['AG06_STAGE_METRICS_ENABLED']=='original' and os.environ['AG06_TELEMETRY_PATH']=='original-trace'
