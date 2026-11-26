"""r4版本及评分边界：不改变旧分母、不接受上传证明、不绕过快照和绝对门槛。"""
import importlib
import importlib.util
from pathlib import Path
import copy
import json
import pytest
import yaml

ROOT=Path(__file__).resolve().parents[2]
MANIFEST=ROOT/'tests/fixtures/ag06-latency-resources/manifest-r4.yaml'


def test_r4_is_explicit_and_keeps_original_formal_counts():
    """新范围必须用新版本且绑定批准原文，不能修改原r3或缩小正式样本。"""
    assert MANIFEST.is_file(),'缺少已批准r4版本清单'
    from tests.ag06_performance.manifest import load_manifest
    value=load_manifest(MANIFEST)
    assert value['recovery_relative_mode']=='strict_equivalent_admission_only'
    assert value['matrix']=={'concurrency':[1,5,20],'batches':3,'warmup_per_cell':12,'samples_per_cell':36}
    assert {'recovery_specification','recovery_plan','recovery_inputs'}<=set(value['files'])


@pytest.mark.parametrize('change',['mode','snapshot','absolute','count','missing_binding'])
def test_r4_rejects_scope_expansion_or_weakened_unchanged_gates(tmp_path,change):
    """恢复例外不能扩展成快照豁免、提高绝对门槛或缩小分母；输入加载即拒绝。"""
    assert MANIFEST.is_file(),'缺少已批准r4版本清单'
    from tests.ag06_performance.manifest import load_manifest,file_sha
    value=yaml.safe_load(MANIFEST.read_text(encoding='utf-8'))
    import shutil
    for entry in value['files'].values():
        target=tmp_path/entry['path'];target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/entry['path'],target)
    if change=='mode':value['recovery_relative_mode']='all_local'
    elif change=='count':value['matrix']['samples_per_cell']=35
    elif change=='missing_binding':value['files'].pop('recovery_specification')
    else:
        entry=value['files']['thresholds'];path=tmp_path/entry['path'];limits=yaml.safe_load(path.read_text())
        key='deterministic_regression_maximum' if change=='snapshot' else 'readonly_recovery_p95_ms'
        limits['performance'][key]=0.2 if change=='snapshot' else 3000
        path.write_text(yaml.safe_dump(limits),encoding='utf-8');entry['sha256']=file_sha(path)
    target=tmp_path/'manifest.yaml';target.write_text(yaml.safe_dump(value),encoding='utf-8')
    with pytest.raises(ValueError):load_manifest(target,root=tmp_path)


@pytest.mark.parametrize('proof',[True,{'status':'equivalent'},None])
def test_r4_comparison_cannot_exempt_with_json_or_no_proof(proof):
    """评分入口仅凭当前受信活体凭证改变适用性，缺证据原相对阻塞保持。"""
    name='tests.ag06_performance.local_r4'
    assert importlib.util.find_spec(name) is not None,'缺少r4局部受信评分入口'
    module=importlib.import_module(name)
    pairs={('control',5,1):{'readonly_recovery':100},('candidate',5,1):{'readonly_recovery':120},
           ('control',5,2):{'readonly_recovery':100},('candidate',5,2):{'readonly_recovery':120}}
    if proof is None:assert module.has_regression(pairs,recovery_proof=proof) is True
    else:
        with pytest.raises(ValueError):module.has_regression(pairs,recovery_proof=proof)


@pytest.mark.parametrize('damage',['empty','nan','negative','rss','dead','low_memory'])
def test_r4_resources_reject_invalid_readings_but_have_no_free_memory_floor(damage):
    """缺资源、非法读数、进程退出阻塞；可用内存低本身仍按用户要求不设门槛。"""
    module=importlib.import_module('tests.ag06_performance.local_r4')
    assert hasattr(module,'resources_valid'),'缺少r4资源证据完整性检查'
    rows=[{'timestamp':1,'total_bytes':100,'available_bytes':20,'process_rss_bytes':10,
           'system_cpu_percent':1.0,'process_cpu_percent':0.0}];alive=True
    if damage=='empty':rows=[]
    elif damage=='nan':rows[0]['system_cpu_percent']=float('nan')
    elif damage=='negative':rows[0]['available_bytes']=-1
    elif damage=='rss':rows[0]['process_rss_bytes']=0
    elif damage=='dead':alive=False
    else:rows[0]['available_bytes']=1
    assert module.resources_valid(rows,alive) is (damage=='low_memory')


def test_r4_registered_policy_keeps_all_mandatory_actions_and_other_projects():
    """V2正式入口必须绑定r4，保留全部必需动作和其他项目定义，不能只改临时CLI。"""
    from tests.acceptance.models import load_policy,load_task_manifest
    policy_path=ROOT/'config/acceptance/verification-policy-ag06-r4.yaml'
    task_path=ROOT/'config/acceptance/tasks/ag06-latency-resources-r4.yaml'
    assert policy_path.is_file() and task_path.is_file(),'缺少r4受信动作和任务绑定'
    old=load_policy(ROOT/'config/acceptance/verification-policy-ag06-control-correctness-r1.yaml')
    new=load_policy(policy_path)
    before=load_task_manifest(ROOT/'config/acceptance/tasks/ag06-latency-resources-control-correctness-r1.yaml',ROOT/'config/acceptance/task-manifest.schema.yaml',old)
    after=load_task_manifest(task_path,ROOT/'config/acceptance/task-manifest.schema.yaml',new)
    assert set(before.mandatory_actions)==set(after.mandatory_actions)
    assert all(new.actions[key]==value for key,value in old.actions.items() if 'ag06' not in key)
    # 每个真正接受manifest的AG06命令都改用新文件，不能残留旧口径执行却报告r4。
    raw=yaml.safe_load(policy_path.read_text(encoding='utf-8'))
    for key,action in raw['actions'].items():
        if 'ag06' not in key:continue
        arguments=action.get('parameters',{}).get('arguments',[])
        if '--manifest' in arguments:
            assert arguments[arguments.index('--manifest')+1]=='tests/fixtures/ag06-latency-resources/manifest-r4.yaml'
