"""AG06可控局部基准：真实版本快照/投影/MySQL与无模型只读恢复独立测量。"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time

def measure_operation(operation,*,warmup,samples,concurrency):
    """执行固定操作，预热不进入正式分位；异常作为原样本保留而非隐式重试。"""
    if any(type(v) is not int or v<=0 for v in (samples,concurrency)) or type(warmup) is not int or warmup<0:
        raise ValueError("基准样本和并发必须为正整数，预热不能为负")
    def one(_index):
        """只计当前操作，不含工位等待；产品内部队列仍由操作自己产生和计时。"""
        start=time.perf_counter_ns()
        try:
            value=operation()
            return ((time.perf_counter_ns()-start)/1_000_000,value,None)
        except Exception as error:
            return ((time.perf_counter_ns()-start)/1_000_000,None,type(error).__name__)
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        pre=list(pool.map(one,range(warmup)))
        # 预热失败后不伪造正式零耗时；完整性检查将此报告判为未完成。
        rows=[] if any(row[2] for row in pre) else list(pool.map(one,range(samples)))
    return {"warmup":len(pre),"samples_ms":[r[0] for r in rows],
            "results":[r[1] for r in rows],"errors":[r[2] for r in [*pre,*rows] if r[2]]}

def run_local(manifest_path,freeze_path,output):
    """运行双版本C1/C5/C20三批局部对照，完整样本及零错误才允许通过。"""
    from tests.ag06_performance.runner import validate_freeze,reserve_output,_prepare_variants
    from tests.ag06_performance.manifest import load_manifest,repository_root,file_sha
    from tests.ag05_evaluation import performance as base
    from tests.ag05_evaluation.live_backend import ProductionLiveBackend
    from tests.ag06_performance.resources import ResourceMonitor
    from tests.ag06_performance.preparation import PreparationEnvironment
    manifest=load_manifest(manifest_path);frozen=validate_freeze(freeze_path,manifest_path)
    output=reserve_output(output);variants=_prepare_variants(manifest_path,frozen,output)
    root=repository_root(manifest_path)
    spec=base.load_performance_spec(root/manifest["files"]["ag05_manifest"]["path"])
    scenarios=base._load_performance_scenarios(root/manifest["files"]["ag05_manifest"]["path"],spec)
    recovery=next(j for j in spec.journeys if j.journey_type=="readonly_recovery")
    report={"status":"running","mode":"local_controlled","freeze_sha256":file_sha(freeze_path),"cells":[]}
    failures=[]
    pairs={}
    for planned in base.build_cells(spec):
        variant=variants[planned.variant]
        target=output.parent/f"{output.stem}-{planned.variant}-c{planned.concurrency}-b{planned.batch}-worker.json"
        command=[sys.executable,str(root/"tests/ag06_performance/local_worker.py"),
            "--root",str(variant.agent_root),"--config",str(variant.config_path),
            "--concurrency",str(planned.concurrency),"--output",str(target)]
        completed=subprocess.run(command,env={**os.environ,"PYTHONUTF8":"1"},capture_output=True)
        # 子进程失败必须保留原始诊断，不能只保存failed布尔值而丢失首轮原因。
        target.with_suffix('.log').write_bytes(completed.stdout+completed.stderr)
        worker=json.loads(target.read_text(encoding="utf-8")) if target.is_file() else {"status":"failed","workloads":[]}
        if completed.returncode or worker["status"]!="passed":
            failures.append("local_worker_failed")
        # 恢复链路用正式Spring测试桥准备可恢复目标；每样本独立scope，计时不含前置。
        owner=ProductionLiveBackend(variant.config_path,f"{output.stem}-{planned.variant}-c{planned.concurrency}-b{planned.batch}-recovery",
            environment_factory=PreparationEnvironment)
        monitor=None;rows=[];resources=[]
        try:
            owner.start();monitor=ResourceMonitor(owner.environment);monitor.start()
            warm=[base.PlannedSample(f"local-w-{i}",recovery.scenario_id,recovery.journey_type,recovery.driver,i,"warmup") for i in range(10)]
            pre=base._run_phase(warm,scenarios,owner.environment,variant.config_path,planned.concurrency)
            if not any(base._sample_failed(row) for row in pre):
                samples=[base.PlannedSample(f"local-s-{i}",recovery.scenario_id,recovery.journey_type,recovery.driver,i,"sample") for i in range(100)]
                rows=base._run_phase(samples,scenarios,owner.environment,variant.config_path,planned.concurrency)
            if len(rows)!=100 or any(base._sample_failed(row) for row in [*pre,*rows]):
                failures.append("readonly_recovery_failed")
        finally:
            if monitor:resources=monitor.stop()
            owner.close()
        recovery_p95=base.quantile([r["first_content_ms"] for r in rows],0.95)
        groups={g["name"]:base.quantile(g["samples_ms"],0.95) for g in worker.get("workloads",[])}
        groups["readonly_recovery"]=recovery_p95
        cell={"variant":planned.variant,"concurrency":planned.concurrency,"batch":planned.batch,
              "worker":worker,"worker_exit_code":completed.returncode,"readonly_recovery_warmups":pre,
              "readonly_recovery_samples":rows,"readonly_recovery_p95_ms":recovery_p95,
              "resource_observations":resources,"metrics":groups}
        report["cells"].append(cell);pairs[(planned.variant,planned.concurrency,planned.batch)]=groups
        if planned.variant=="candidate":
            if any(value is not None and value>1000 for name,value in groups.items() if name.startswith("projection:")):
                failures.append("projection_absolute_failed")
            if recovery_p95 is None or recovery_p95>2000:
                failures.append("readonly_recovery_absolute_failed")
        # 按同条件同组比较；至少两批超过10%才构成可控退化。
        for concurrency in (1,5,20):
            counts={}
            for batch in (1,2,3):
                control=pairs.get(("control",concurrency,batch),{})
                candidate=pairs.get(("candidate",concurrency,batch),{})
                for name,value in candidate.items():
                    before=control.get(name)
                    if before is not None and value is not None and before>0 and value>before*1.10:
                        counts[name]=counts.get(name,0)+1
            if any(n>=2 for n in counts.values()):failures.append("deterministic_regression_failed")
        report["failures"]=list(dict.fromkeys(failures));base._atomic_json(output,report)
        print(json.dumps({"variant":planned.variant,"concurrency":planned.concurrency,"batch":planned.batch,"errors":len(failures)}),flush=True)
        if failures:break
    report["status"]="passed" if len(report["cells"])==18 and not failures else "failed"
    base._atomic_json(output,report)
    return report
