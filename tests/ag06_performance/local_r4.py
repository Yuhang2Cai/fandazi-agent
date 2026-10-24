"""r4零模型局部矩阵：只对严格等价恢复受理增加例外，原快照/绝对/完整性门槛保持。

复用原六组CPU/快照worker与真实恢复旅程；双源规范归档、真实JVM前置及每格
活体回执先验证，再决定恢复相对适用性。失败保存已有样本，不拼旧轮或启动付费模型。
"""
from pathlib import Path
import copy
import json
import math
import os
import subprocess
import sys
from tests.ag06_performance import local as old
from tests.ag06_performance.recovery_equivalence import require_recovery_proof,verify_recovery_equivalence
from tests.ag06_performance.recovery_environment import prepare_support,probe_variant,RecoveryEnvironment,recovery_samples
from tests.ag06_performance.manifest import load_manifest,repository_root,file_sha
from tests.ag06_performance.resources import ResourceMonitor
from tests.ag05_evaluation import performance as base


def resources_valid(rows,alive):
    """核对真实进程和有限资源读数；不新增可用内存下限，也不把缺数据当正常零值。"""
    if alive is not True or not rows:return False
    keys=('timestamp','total_bytes','available_bytes','process_rss_bytes','system_cpu_percent','process_cpu_percent')
    for row in rows:
        if any(type(row.get(k)) not in (int,float) or not math.isfinite(row[k]) or row[k]<0 for k in keys):return False
        if (row['timestamp']<=0 or row['total_bytes']<=0 or row['process_rss_bytes']<=0
                or row['available_bytes']>row['total_bytes']):return False
    return True


def comparisons(pairs,*,projection_proof=None,recovery_proof=None):
    """保留所有成对原始值；恢复相对项必须持当前活体凭证才标注N/A。"""
    if recovery_proof is not None:require_recovery_proof(recovery_proof)
    rows=old.local_comparisons(pairs,projection_proof=projection_proof)
    for row in rows:
        if row['metric']=='readonly_recovery' and recovery_proof is not None:
            row['relative_status']='not_applicable_unchanged_recovery_admission'
    return rows


def has_regression(pairs,*,projection_proof=None,recovery_proof=None):
    """仅移除已证明未变受理相对项；快照或缺证明的恢复两批>10%仍原样阻塞。"""
    selected=pairs
    if recovery_proof is not None:
        require_recovery_proof(recovery_proof)
        selected={key:{name:value for name,value in metrics.items() if name!='readonly_recovery'}
                  for key,metrics in pairs.items()}
    return old.has_local_regression(selected,projection_proof=projection_proof)


def load_inputs(manifest,root):
    """读取清单固定的完整r4输入和仪器摘要，拒绝把任意文件当受信等价基线。"""
    value=json.loads((root/manifest['files']['recovery_inputs']['path']).read_text(encoding='utf-8'))
    if (value.get('schema_version')!='ag06-recovery-inputs-r4'
            or value.get('baseline_phone_revision')!='e65a7b8b24d41cd8a957e61d049070a13b228e6c'
            or value.get('fixture')!='goalSeed:goal-recovery' or value.get('request_action')!='retry_reads'
            or value.get('measurement')!='POST_goal_recoveries_to_202'
            or value.get('jvm_arguments')!=['-Xms128m','-Xmx512m']
            or not value.get('driver_files') or not value.get('spring_config_digest')):
        raise ValueError('r4基线或输入构造不完整')
    for name,sha in value['driver_files'].items():
        path=(root/name).resolve()
        if not path.is_relative_to(root) or file_sha(path)!=sha:raise ValueError('r4受信仪器漂移')
    return value


def run_local(manifest_path,freeze_path,output):
    """新完整18格局部复验；无模型前置，缺证据或确定失败停止，所有旧结果保持。"""
    from tests.ag06_performance.runner import validate_freeze,reserve_output,_prepare_variants
    from tests.ag06_performance.equivalence import verify_projection_equivalence,runtime_request,projection_input_identity
    manifest=load_manifest(manifest_path);frozen=validate_freeze(freeze_path,manifest_path)
    if manifest['schema_version']!='ag06-performance-r4':raise ValueError('r4入口拒绝其他清单')
    root=repository_root(manifest_path);inputs=load_inputs(manifest,root)
    output=reserve_output(output);old._check_frozen_driver(root,frozen)
    report={'status':'running','mode':'local_controlled_r4','freeze_sha256':file_sha(freeze_path),'cells':[],
            'model_calls':0,'failures':[],'recovery_relative_mode':manifest['recovery_relative_mode']}
    failures=[];pairs={};proof=None
    try:
        variants=_prepare_variants(manifest_path,frozen,output)
        probe=root/'tests/fixtures/ag06-latency-resources/RecoveryRuntimeProbe.java'
        variants={name:prepare_support(v,inputs,probe,output.parent/(name+'-runtime-support')) for name,v in variants.items()}
        # 正式样本前先亲跑双边一条原受理，取得当前进程不可从JSON恢复的有限凭证。
        proof=verify_recovery_equivalence(variants,inputs,probe_variant)
        report['recovery_equivalence_before']=proof.receipt();base._atomic_json(output,report)
        projection=verify_projection_equivalence(variants['control'].agent_root,variants['candidate'].agent_root,
            runtime_request(output.parent/'projection-equivalence-before'),projection_input_identity())
        report['projection_relative']={'status':'not_applicable','before_proof':projection}
        spec=base.load_performance_spec(root/manifest['files']['ag05_manifest']['path'])
        for cell in base.build_cells(spec):
            variant=variants[cell.variant]
            target=output.parent/f'{output.stem}-{cell.variant}-c{cell.concurrency}-b{cell.batch}-worker.json'
            command=[sys.executable,str(root/'tests/ag06_performance/local_worker.py'),'--root',str(variant.agent_root),
                '--config',str(variant.config_path),'--concurrency',str(cell.concurrency),'--output',str(target),
                '--measurement-kind',manifest['local_measurement']['kind']]
            completed=subprocess.run(command,capture_output=True,env={**os.environ,'PYTHONUTF8':'1'})
            target.with_suffix('.log').write_bytes(completed.stdout+completed.stderr)
            worker=json.loads(target.read_text(encoding='utf-8')) if target.is_file() else {'status':'failed'}
            if completed.returncode:failures.append('local_worker_failed')
            try:metrics,absolute=old.summarize_worker(worker,measurement_kind=manifest['local_measurement']['kind'],require_warmup_raw=True)
            except ValueError:
                metrics={};absolute={};failures.append('local_worker_evidence_invalid')
            label=f'{output.stem}-{cell.variant}-c{cell.concurrency}-b{cell.batch}-recovery'
            environment=RecoveryEnvironment(variant.config_path,label,variant.recovery_support,inputs)
            monitor=None;pre=[];rows=[];resources=[];alive=False
            try:
                environment.start();monitor=ResourceMonitor(environment);monitor.start()
                pre=recovery_samples(environment,variant.config_path,10,'warmup',cell.concurrency)
                proof.observe(cell.variant,environment,pre)
                rows=recovery_samples(environment,variant.config_path,100,'sample',cell.concurrency)
                proof.observe(cell.variant,environment,rows)
            except (ValueError,OSError,RuntimeError) as error:
                failures.append('recovery_runtime_or_receipt_invalid')
                report['last_error_type']=type(error).__name__
            finally:
                if monitor:resources=monitor.stop()
                alive=bool(environment.processes) and all(p.process and p.process.poll() is None for p in environment.processes)
                environment.close()
            p95=base.quantile([r['first_content_ms'] for r in rows],.95)
            if len(pre)!=10 or len(rows)!=100 or any(base._sample_failed(r) for r in [*pre,*rows]):
                failures.append('readonly_recovery_failed')
            metrics['readonly_recovery']=p95
            row={'variant':cell.variant,'concurrency':cell.concurrency,'batch':cell.batch,'worker':worker,
                'worker_exit_code':completed.returncode,'readonly_recovery_warmups':pre,'readonly_recovery_samples':rows,
                'readonly_recovery_p95_ms':p95,'resource_observations':resources,'metrics':metrics,
                'projection_absolute_metrics':absolute,'measurement_kind':manifest['local_measurement']['kind'],'processes_alive':alive}
            if not resources_valid(resources,alive):failures.append('resource_observation_invalid')
            report['cells'].append(row);pairs[(cell.variant,cell.concurrency,cell.batch)]=metrics
            # 绝对门槛和失败分母与r3相同；N/A从不适用于恢复2秒或投影单次1秒。
            if cell.variant=='candidate':
                if any(v>1000 for v in absolute.values()):failures.append('projection_absolute_failed')
                if p95 is None or p95>2000:failures.append('readonly_recovery_absolute_failed')
            if not failures:
                if has_regression(pairs,projection_proof=projection,recovery_proof=proof):
                    failures.append('deterministic_regression_failed')
                report['paired_comparisons']=comparisons(pairs,projection_proof=projection,recovery_proof=proof)
            report['failures']=list(dict.fromkeys(failures));base._atomic_json(output,report)
            print(json.dumps({'variant':cell.variant,'concurrency':cell.concurrency,'batch':cell.batch,'errors':len(failures),'model_calls':0}),flush=True)
            if failures:break
        # 全过程结束前重新读真实源码/字节码/JAR/JDK及投影探针，不把前置等价沿用到漂移后。
        report['recovery_equivalence_after']=proof.receipt()
        after=verify_projection_equivalence(variants['control'].agent_root,variants['candidate'].agent_root,
            runtime_request(output.parent/'projection-equivalence-after'),projection_input_identity())
        if after['identity_sha256']!=projection['identity_sha256']:raise ValueError('投影身份运行中漂移')
        report['projection_relative']['after_proof']=after
        old._check_frozen_driver(root,frozen);load_inputs(manifest,root)
    except (ValueError,OSError,subprocess.SubprocessError) as error:
        failures.append('equivalence_or_runtime_unproven');report['last_error_type']=type(error).__name__
    report['failures']=list(dict.fromkeys(failures))
    report['status']='passed' if len(report['cells'])==18 and not failures else 'failed'
    base._atomic_json(output,report)
    return report
