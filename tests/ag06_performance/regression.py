"""AG06完整质量回归：使用已消费的120条金标，独立输出，不改AG05消费封条。"""
from pathlib import Path
import os
import hashlib
import json
import shutil
import subprocess
import sys
import yaml
from tests.ag06_performance.manifest import load_manifest,repository_root
from tests.ag06_performance.runner import reserve_output,_configuration
from tests.ag05_evaluation.live_backend import ProductionLiveBackend,load_selected_scenarios
from tests.ag05_evaluation.live import run_live_scenarios
from tests.ag05_evaluation.artifacts import score_live_file
from tests.ag05_evaluation.performance import _atomic_json

ROOT=Path(__file__).resolve().parents[2]

def validate_regression_identity(rows):
    """与原120条身份及顺序逐项比较，拒绝子集、重复、乱序与伪造的新盲测身份。"""
    original,_=load_selected_scenarios(ROOT/"tests/fixtures/ag05-end-to-end/manifest.yaml","heldout")
    if len(rows)!=120 or [r["scenario_id"] for r in rows]!=[r["scenario_id"] for r in original]:
        raise ValueError("AG06回归必须包含原完整120条固定身份")
    return len(rows)

def _run_joint(manifest_path,output):
    """亲跑全部固定金标并沿原评分器评分；异常留检查点，不生成新的留出消费封条。"""
    manifest=load_manifest(manifest_path);root=repository_root(manifest_path)
    rows,corpus=load_selected_scenarios(root/manifest["files"]["ag05_manifest"]["path"],"heldout")
    validate_regression_identity(rows);output=reserve_output(output)
    owner=ProductionLiveBackend(_configuration(),output.stem+"-regression")
    metadata={"manifest":manifest["files"]["ag05_manifest"]["path"],"version":corpus["version"],
              "split":"heldout","mode":"regression"}
    latest={"status":"running","corpus":metadata,"evaluation_mode":"regression","scenarios":[]}
    def checkpoint(value):
        """每完成一条原子落盘，并保存原分母，异常不能删除已消费的样本。"""
        nonlocal latest
        latest={**value,"corpus":metadata,"evaluation_mode":"regression"}
        _atomic_json(output,latest)
    try:
        owner.start()
        report=run_live_scenarios(rows,owner,checkpoint=checkpoint)
        latest={**report,"corpus":metadata,"evaluation_mode":"regression"}
        _atomic_json(output,latest)
        latest["score"]=score_live_file(output,root/manifest["files"]["thresholds"]["path"])
        latest["status"]=latest["score"]["status"]
    except Exception as error:
        latest["status"]="interrupted";latest["interruption"]={"type":type(error).__name__,"code":getattr(error,"code",None)}
    finally:
        owner.close();_atomic_json(output,latest)
    return latest


LAYERS=('intent13','context','task-lifecycle','goal-recovery')
"""沿原AG01—04固定分母执行，不能仅用联合组取代分层质量。"""


def validate_quality_bundle(joint,layers):
    """四层固定分母及联合评分须全部通过；返回总场景数，不改变原评分阈值。"""
    if set(layers)!=set(LAYERS):raise ValueError('分层质量结果缺失')
    for name,row in layers.items():
        if row.get('total')!=(80 if name=='goal-recovery' else 120) or row.get('passed') is not True:
            raise ValueError('分层质量未通过：'+name)
    if joint.get('status')!='passed':raise ValueError('联合120条质量未通过')
    return 560


def _required(name):
    """仅接受调用方提供的现存私有配置/历史证据路径，不在仓库猜测凭据。"""
    value=os.getenv(name)
    if not value or not Path(value).is_file():raise ValueError('缺少质量输入路径：'+name)
    return Path(value).resolve()


def reuse_context(target):
    """只复用策略及原固定数据身份一致的独立上下文层；不覆盖联合入口的真实验收。"""
    from tests.run_context_coreference_evaluation import policy_fingerprint
    from tests.ag05_evaluation.layered_quality import validate_layer_result
    source=_required('AG06_CONTEXT_RESULT');document=json.loads(source.read_text(encoding='utf-8'))
    config=yaml.safe_load((ROOT/'config/context_coreference_evaluation.yaml').read_text(encoding='utf-8'))
    # 该层通过独立HTTP回调执行，不进入本次池/流/任务入口；仍逐字核解析、规则、预算与评分器。
    if document.get('policy')!=policy_fingerprint(config):raise ValueError('上下文策略变化，禁止复用')
    # 原AG05沿用的是CC08最终v6，而非已消费的初始240语料；版本/实际文件/样本身份都须绑定。
    data_root=ROOT/'tests/fixtures/context-quality-v6'
    manifest=yaml.safe_load((data_root/'manifest.yaml').read_text(encoding='utf-8'))
    heldout=data_root/'heldout.yaml'
    expected_ids=[row['id'] for row in yaml.safe_load(heldout.read_text(encoding='utf-8'))['scenarios']]
    if (document.get('dataset_version')!=manifest['version']
            or document.get('data_sha256')!=manifest['files']['heldout']['sha256']
            or hashlib.sha256(heldout.read_bytes()).hexdigest()!=document['data_sha256']
            or [row.get('id') for row in document.get('rows',[])]!=expected_ids):
        raise ValueError('上下文数据或样本身份变化，禁止复用')
    summary=validate_layer_result('context',document)
    if Path(target).exists():raise FileExistsError('禁止覆盖质量证据')
    shutil.copyfile(source,target)
    return {**summary,'origin':'reused_unaffected','source':str(source),
        'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'policy':document['policy'],
        'reason':'独立HTTP解析器、规则、预算、配置和评分器未变；入口/池/任务组合另在本轮完整联合与安全组实跑'}


def _execute_layer(name,target):
    """顺序运行固定原生产评分器，保存完整stdout/stderr；失败不重试、不继续拼接通过。"""
    from tests.ag05_evaluation.layered_quality import validate_layer_result
    if name=='context':return reuse_context(target)
    common=['--output',str(target)]
    if name=='intent13':
        args=['-m','tests.intent13_current_quality',*common,'--model-env',str(_required('AG05_MODEL_ENV')),
            '--baseline',str(_required('AG05_INTENT13_BASELINE'))]
    elif name=='task-lifecycle':
        _required('AG03_TASK_ONLINE_CONFIG')
        args=['-m','tests.run_task_lifecycle_online','--manifest',str(ROOT/'tests/fixtures/task-lifecycle-online-r2/manifest.json'),
            '--split','holdout','--holdout-role','diagnostic_replay',*common]
    elif name=='goal-recovery':
        args=['-m','tests.run_goal_recovery_online','--manifest',str(ROOT/'tests/fixtures/goal-recovery/manifest.json'),
            '--split','holdout','--holdout-role','diagnostic_replay','--config',str(_required('AG04_GOAL_ONLINE_CONFIG')),*common]
    else:raise ValueError('未知质量层')
    if target.exists():raise FileExistsError('禁止覆盖质量证据')
    # 真实长组增量JSONL由原运行器落盘；完整控制台另独占保存，不向共享文档转发私密异常正文。
    with target.with_suffix('.log').open('xb') as log:
        completed=subprocess.run([sys.executable,*args],cwd=ROOT,env=os.environ.copy(),stdout=log,stderr=subprocess.STDOUT)
    if completed.returncode:raise RuntimeError(name+'命令失败，退出码'+str(completed.returncode))
    document=json.loads(target.read_text(encoding='utf-8'))
    return {**validate_layer_result(name,document),'origin':'new_run','exit_code':completed.returncode,
        'result':target.name,'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}


def run_regression(manifest_path,output):
    """一次编排四层440与联合120；保留全部已消费身份、首次失败和每层完成检查点。"""
    load_manifest(manifest_path);output=reserve_output(output)
    report={'status':'running','evaluation_mode':'regression','expected_cases':560,'layers':{},'joint':None}
    source_paths=sorted(p for folder in ['service','conversation','intent','dag','goals','config','tests']
        for suffix in ['*.py','*.yaml'] for p in (ROOT/folder).rglob(suffix))
    def hashes():
        """公共驱动/配置也绑定，不能在长组中途改产品后沿用先前通过结果。"""
        return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths}
    report['source_sha256']=hashes()
    try:
        for name in LAYERS:
            report['active_layer']=name;_atomic_json(output,report)
            report['layers'][name]=_execute_layer(name,output.with_name(name+'-'+output.stem+'.json'))
            _atomic_json(output,report)
            print(json.dumps({'quality_layer':name,'status':'passed','origin':report['layers'][name]['origin']}),flush=True)
        report['active_layer']='joint';_atomic_json(output,report)
        report['joint']=_run_joint(manifest_path,output.with_name('joint-'+output.name))
        validate_quality_bundle(report['joint'],report['layers'])
        if hashes()!=report['source_sha256']:raise ValueError('质量阶段源码或配置漂移')
        report['status']='passed'
    except Exception as error:
        report['status']='failed';report['error_type']=type(error).__name__
    finally:_atomic_json(output,report)
    return report
