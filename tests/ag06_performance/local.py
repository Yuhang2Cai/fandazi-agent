"""AG06可控局部基准：真实版本快照/投影/MySQL与无模型只读恢复独立测量。"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import hashlib
import json
import math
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
            "results":[r[1] for r in rows],"errors":[r[2] for r in [*pre,*rows] if r[2]],
            "warmup_samples_ms":[r[0] for r in pre],"warmup_errors":[r[2] for r in pre if r[2]]}


def _microbenchmark():
    """从当前受信驱动绝对路径加载仪器；控制业务根不需要包含新增AG06测试包。"""
    path=Path(__file__).with_name('microbenchmark.py')
    specification=importlib.util.spec_from_file_location('ag06_micro_measurement',path)
    module=importlib.util.module_from_spec(specification);specification.loader.exec_module(module)
    return module


def measure_projection(operation,*,concurrency,measurement_kind):
    """按显式版本执行投影；r2正式批量固定，外部不能传小参数缩减分母。"""
    if measurement_kind=='single-call-r1':
        return measure_operation(operation,warmup=10,samples=100,concurrency=concurrency)
    if measurement_kind!='projection-microbatch-r2':raise ValueError('未知投影测量策略')
    instrument=_microbenchmark()
    raw=instrument.measure_micro_operation(operation,warmup=10,samples=100,
        concurrency=concurrency,iterations=1000)
    try:
        summary=instrument.validate_micro_result(raw,warmup=10,samples=100,iterations=1000)
    except ValueError:
        # 原始部分批和异常位置仍交给worker落盘；不能只抛异常而丢掉首失败证据。
        return {**raw,'samples_ms':[],'warmup':len(raw['warmup_batches']),
                'errors':raw['errors'] or [{'type':'InvalidMeasurementEvidence'}]}
    return {**raw,**summary}


def summarize_worker(worker,*,measurement_kind,require_warmup_raw=False):
    """核对六组完整原始证据，分别返回相对成本和投影单次绝对尾延迟。

    不信任worker成功标签或已存汇总；r2每次从100000单次记录重算，非法输入抛ValueError。
    r1继续原100单次P95口径，不读取或合并其他轮的任何格。
    """
    from tests.ag05_evaluation.performance import quantile
    if measurement_kind not in {'single-call-r1','projection-microbatch-r2'}:
        raise ValueError('未知局部测量策略')
    if not isinstance(worker,dict) or worker.get('status')!='passed':raise ValueError('局部worker失败')
    if measurement_kind=='projection-microbatch-r2' and worker.get('measurement_kind')!=measurement_kind:
        raise ValueError('局部worker测量身份漂移')
    workloads=worker.get('workloads')
    expected={f'snapshot:{n}' for n in (1,4,8)}|{f'projection:{n}' for n in (20,100,500)}
    if (not isinstance(workloads,list) or len(workloads)!=6 or any(not isinstance(row,dict) for row in workloads)
            or {row.get('name') for row in workloads}!=expected):raise ValueError('局部工作负载缺失或重复')
    relative={};absolute={}
    for group in workloads:
        name=group['name']
        if name.startswith('projection:') and measurement_kind=='projection-microbatch-r2':
            summary=_microbenchmark().validate_micro_result(group,warmup=10,samples=100,iterations=1000)
            relative[name+':batch_amortized_p95_ms']=summary['batch_amortized_p95_ms']
            absolute[name+':individual_p95_ms']=summary['individual_p95_ms']
        else:
            values=group.get('samples_ms')
            if (group.get('errors')!=[] or group.get('warmup')!=10 or not isinstance(values,list)
                    or len(values)!=100 or any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in values)):
                raise ValueError('局部单次证据缺样或无效')
            if require_warmup_raw:
                # r3要求原始预热也可核对；旧r1/r2报告仍按其原版本解释，不追改历史通过条件。
                pre=group.get('warmup_samples_ms')
                if (not isinstance(pre,list) or len(pre)!=10 or group.get('warmup_errors')!=[]
                        or any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in pre)):
                    raise ValueError('局部预热原始记录缺失或无效')
            relative[name]=quantile(values,0.95)
            if name.startswith('projection:'):absolute[name]=relative[name]
    return relative,absolute


def _projection_exclusions(proof):
    """仅接受受信刚取证的完整投影收据，拒绝布尔值、片段及与当前输入不符的旧证明。"""
    if proof is None:return frozenset()
    from tests.ag06_performance.equivalence import projection_input_identity,compare_runtime_records
    if (not isinstance(proof,dict) or proof.get('status')!='equivalent'
            or proof.get('relative_status')!='not_applicable' or proof.get('scope')!='projection-only'
            or proof.get('input_events')!=[20,100,500] or not isinstance(proof.get('runtime_identity'),dict)):
        raise ValueError('不能用上传标记或片段证明豁免相对门槛')
    identity=proof['runtime_identity'];inputs=projection_input_identity()
    encoded=json.dumps(identity,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
    if (proof.get('identity_sha256')!=hashlib.sha256(encoded).hexdigest()
            or identity.get('input_identity')!=inputs
            or proof.get('project_files')!=inputs['baseline_files']
            or identity.get('project_files')!=inputs['baseline_files']
            or proof.get('runtime_file_count')!=len(identity.get('runtime_files',{}))):
        raise ValueError('投影等价收据身份缺失或已过期')
    compare_runtime_records(identity,identity)
    return frozenset(f'projection:{count}:batch_amortized_p95_ms' for count in (20,100,500))


def local_comparisons(pairs,*,projection_proof=None):
    """保留每个真实配对比值及适用性；不适用不能展示为零退化或删除慢值。"""
    excluded=_projection_exclusions(projection_proof);rows=[]
    for concurrency in (1,5,20):
        for batch in (1,2,3):
            control=pairs.get(('control',concurrency,batch),{})
            candidate=pairs.get(('candidate',concurrency,batch),{})
            for name,value in sorted(candidate.items()):
                before=control.get(name)
                if before is None or value is None:continue
                rows.append({'concurrency':concurrency,'batch':batch,'metric':name,
                    'control':before,'candidate':value,'candidate_over_control':value/before if before>0 else None,
                    'relative_status':'not_applicable' if name in excluded else 'required'})
    return rows


def has_local_regression(pairs,*,projection_proof=None)->bool:
    """沿原规则核对同并发、同负载三批：至少两批严格超过10%才阻塞。

    输入为(版本,并发,批次)到已核验指标的映射；缺对不虚构退化，完整性另行门控。
    不跨并发或指标累计，不改动原始数据，供正式执行及回归反例共同调用。
    """
    excluded=_projection_exclusions(projection_proof)
    for concurrency in (1,5,20):
        counts={}
        for batch in (1,2,3):
            control=pairs.get(('control',concurrency,batch),{})
            candidate=pairs.get(('candidate',concurrency,batch),{})
            for name,value in candidate.items():
                # 仅r3真实等价的三种投影均摊相对项可不适用，快照/恢复永远不在此集合。
                if name in excluded:continue
                before=control.get(name)
                if before is not None and value is not None and before>0 and value>before*1.10:
                    counts[name]=counts.get(name,0)+1
        if any(number>=2 for number in counts.values()):return True
    return False


def _check_frozen_driver(root,frozen):
    """正式r3取证前后核对全部驱动Git原字节，防止运行中使用未提交或漂移的门控。"""
    revision=frozen['sources']['candidate']['agent']
    for path in (root/'tests/ag06_performance').glob('*.py'):
        relative=path.relative_to(root).as_posix()
        try:expected=subprocess.check_output(['git','-C',str(root),'show',revision+':'+relative],stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError as error:raise ValueError('冻结候选缺验收驱动') from error
        if path.read_bytes()!=expected:raise ValueError('正式验收驱动漂移：'+relative)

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
    measurement_kind=manifest.get('local_measurement',{}).get('kind','single-call-r1')
    projection_proof=None
    if manifest.get('projection_relative_mode')=='equivalent_or_r2':
        from tests.ag06_performance.equivalence import verify_projection_equivalence,runtime_request,projection_input_identity
        try:
            _check_frozen_driver(root,frozen)
            projection_proof=verify_projection_equivalence(variants['control'].agent_root,variants['candidate'].agent_root,
                runtime_request(output.parent/'projection-equivalence-before'),projection_input_identity())
            report['projection_relative']={'status':'not_applicable','reason':'受信完整实现/依赖/输入/运行时等价',
                'before_proof':projection_proof}
        except (ValueError,OSError,subprocess.SubprocessError) as error:
            # 没有等价证据则不能跳过原r2校准；当前无完整有效校准时明确受阻，不启动业务样本。
            report.update(status='failed',failures=['projection_equivalence_unproven'],equivalence_error_type=type(error).__name__)
            base._atomic_json(output,report);return report
    for planned in base.build_cells(spec):
        variant=variants[planned.variant]
        target=output.parent/f"{output.stem}-{planned.variant}-c{planned.concurrency}-b{planned.batch}-worker.json"
        command=[sys.executable,str(root/"tests/ag06_performance/local_worker.py"),
            "--root",str(variant.agent_root),"--config",str(variant.config_path),
            "--concurrency",str(planned.concurrency),"--output",str(target),
            "--measurement-kind",measurement_kind]
        completed=subprocess.run(command,env={**os.environ,"PYTHONUTF8":"1"},capture_output=True)
        # 子进程失败必须保留原始诊断，不能只保存failed布尔值而丢失首轮原因。
        target.with_suffix('.log').write_bytes(completed.stdout+completed.stderr)
        worker=json.loads(target.read_text(encoding="utf-8")) if target.is_file() else {"status":"failed","workloads":[]}
        if completed.returncode or worker.get("status")!="passed":
            failures.append("local_worker_failed")
        try:groups,projection_absolute=summarize_worker(worker,measurement_kind=measurement_kind,
                require_warmup_raw=manifest.get('projection_relative_mode')=='equivalent_or_r2')
        except ValueError:
            groups={};projection_absolute={};failures.append('local_worker_evidence_invalid')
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
        groups["readonly_recovery"]=recovery_p95
        cell={"variant":planned.variant,"concurrency":planned.concurrency,"batch":planned.batch,
              "worker":worker,"worker_exit_code":completed.returncode,"readonly_recovery_warmups":pre,
              "readonly_recovery_samples":rows,"readonly_recovery_p95_ms":recovery_p95,
              "resource_observations":resources,"metrics":groups,
              "projection_absolute_metrics":projection_absolute,"measurement_kind":measurement_kind}
        report["cells"].append(cell);pairs[(planned.variant,planned.concurrency,planned.batch)]=groups
        if planned.variant=="candidate":
            # 绝对门槛始终使用单次P95，均摊P95再小也不能掩盖慢请求尾部。
            if any(value>1000 for value in projection_absolute.values()):
                failures.append("projection_absolute_failed")
            if recovery_p95 is None or recovery_p95>2000:
                failures.append("readonly_recovery_absolute_failed")
        # 使用原同条件两批规则，批次均摊指标同样不能豁免相对退化门槛。
        if has_local_regression(pairs,projection_proof=projection_proof):failures.append('deterministic_regression_failed')
        report['paired_comparisons']=local_comparisons(pairs,projection_proof=projection_proof)
        report["failures"]=list(dict.fromkeys(failures));base._atomic_json(output,report)
        print(json.dumps({"variant":planned.variant,"concurrency":planned.concurrency,"batch":planned.batch,"errors":len(failures)}),flush=True)
        if failures:break
    if projection_proof is not None:
        try:
            _check_frozen_driver(root,frozen)
            after=verify_projection_equivalence(variants['control'].agent_root,variants['candidate'].agent_root,
                runtime_request(output.parent/'projection-equivalence-after'),projection_input_identity())
            report['projection_relative']['after_proof']=after
            if after['identity_sha256']!=projection_proof['identity_sha256']:
                raise ValueError('完整矩阵期间投影或运行时身份漂移')
        except (ValueError,OSError,subprocess.SubprocessError) as error:
            failures.append('projection_equivalence_invalidated')
            report['projection_relative']['status']='invalidated'
            report['equivalence_error_type']=type(error).__name__
    report['failures']=list(dict.fromkeys(failures))
    report["status"]="passed" if len(report["cells"])==18 and not failures else "failed"
    base._atomic_json(output,report)
    return report
