"""共同正确性对照的受信边界：授权/全文/补丁/父提交漂移必须在付费请求前拒绝。"""
from pathlib import Path
import json
import subprocess
import pytest
from tests.ag06_performance import runner
from tests.ag06_performance.manifest import load_manifest,file_sha

ROOT=Path(__file__).resolve().parents[2]
NEW=ROOT/'tests/fixtures/ag06-latency-resources/manifest-r3-control-correctness-r1.yaml'
OLD=ROOT/'tests/fixtures/ag06-latency-resources/manifest-r3-online-instrumentation-r1.yaml'


def candidate():
    """只读已批准固定输入构造冻结形状；不调用服务、不将测试记录当正式授权。"""
    assert NEW.is_file(),'缺少批准后的共同正确性清单'
    assert hasattr(runner,'make_control_correction_binding'),'缺少对照授权与精确源码绑定'
    manifest=load_manifest(NEW)
    head=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
    return {'status':'frozen','manifest_sha256':file_sha(NEW),'sources':{'control':manifest['control'],
        'candidate':{'agent':head,'phone':'e65a7b8b24d41cd8a957e61d049070a13b228e6c'}},
        'repository_roots':{'agent':str(ROOT)},'files':manifest['files'],'matrix':manifest['matrix'],
        'local_measurement':manifest['local_measurement'],'projection_relative_mode':manifest['projection_relative_mode'],
        'control_correction_authorization':runner.make_control_correction_binding(ROOT,manifest)}


def test_new_control_changes_no_original_threshold_or_denominator():
    """只有指定对照提交和补充绑定可新增；原门槛/旅程/分母/数据字节全部保留。"""
    assert NEW.is_file(),'缺少批准后的共同正确性清单'
    old=load_manifest(OLD);new=load_manifest(NEW)
    assert new['control']=={'agent':'068c5e26422528e7af3812f01da21e0626bd8cf7','phone':old['control']['phone']}
    assert {key:new[key] for key in new if key not in {'control','files'}}=={key:old[key] for key in old if key not in {'control','files'}}
    assert {key:new['files'][key] for key in old['files']}==old['files']
    assert set(new['files'])-set(old['files'])=={'control_correction_specification','control_correction_plan'}


def test_approved_control_binding_and_exact_source_are_accepted(tmp_path):
    """真实Git父提交/完整差异/原始补丁与直接授权均符合时才接受，不靠boolean。"""
    frozen=candidate();path=tmp_path/'freeze.json';path.write_text(json.dumps(frozen),encoding='utf-8')
    assert runner.validate_freeze(path,NEW)['sources']['control']['agent']=='068c5e26422528e7af3812f01da21e0626bd8cf7'


@pytest.mark.parametrize('field,value',[
    ('authorization_sha256','0'*64),('original_agent_control','0'*40),('corrected_agent_control','0'*40),
    ('corrected_tree','0'*40),('patch_sha256','0'*64),('specification_sha256','0'*64),
    ('approved_plan_sha256','0'*64),('authorization_path','../outside.json'),
])
def test_changed_control_proof_is_rejected_before_requests(tmp_path,field,value):
    """每种授权或源码证据损坏必须拒绝；不尝试启动模型、业务或替换原标准。"""
    frozen=candidate();frozen['control_correction_authorization'][field]=value
    path=tmp_path/'bad.json';path.write_text(json.dumps(frozen),encoding='utf-8')
    with pytest.raises(ValueError):runner.validate_freeze(path,NEW)


def test_missing_approval_and_candidate_without_common_fix_are_rejected(tmp_path):
    """新对照不能无授权，候选若缺同一修复也不构成公平共同前提。"""
    frozen=candidate();frozen.pop('control_correction_authorization')
    path=tmp_path/'missing.json';path.write_text(json.dumps(frozen),encoding='utf-8')
    with pytest.raises(ValueError):runner.validate_freeze(path,NEW)
    frozen=candidate();frozen['sources']['candidate']['agent']='81dbbdd6bc479cb5b098abc7e24d6b710306563f'
    path=tmp_path/'old-candidate.json';path.write_text(json.dumps(frozen),encoding='utf-8')
    with pytest.raises(ValueError):runner.validate_freeze(path,NEW)


def test_phone_control_cannot_change_under_agent_only_approval():
    """只批准Agent一文件修复，不允许借同一授权偷偷更换Phone对照。"""
    manifest=load_manifest(NEW);manifest['control']['phone']='0'*40
    with pytest.raises(ValueError):runner.make_control_correction_binding(ROOT,manifest)


def test_non_object_authorization_is_a_rejected_input(tmp_path):
    """授权JSON被破坏为数组时以明确输入拒绝结束，不泄漏内部属性异常或继续请求。"""
    from tests.ag06_performance import control_baseline
    manifest=load_manifest(NEW)
    for key in ('control_correction_specification','control_correction_plan'):
        relative=manifest['files'][key]['path'];target=tmp_path/relative
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/relative).read_bytes())
    parent=(tmp_path/control_baseline.AUTH_PATH).parent;parent.mkdir(parents=True)
    original=(ROOT/control_baseline.AUTH_PATH).parent
    for name in ('approved-plan.md','approved-specification.md'):
        (parent/name).write_bytes((original/name).read_bytes())
    (tmp_path/control_baseline.AUTH_PATH).write_text('[]',encoding='utf-8')
    with pytest.raises(ValueError):runner.make_control_correction_binding(tmp_path,manifest)


def test_new_policy_keeps_other_actions_and_all_required_checks():
    """新版本只为AG06绑定新清单；其他项目动作及本任务必需动作不得减少。"""
    from tests.acceptance.models import load_policy,load_task_manifest
    policy_path=ROOT/'config/acceptance/verification-policy-ag06-control-correctness-r1.yaml'
    task_path=ROOT/'config/acceptance/tasks/ag06-latency-resources-control-correctness-r1.yaml'
    assert policy_path.is_file() and task_path.is_file(),'缺少共同正确性受信动作绑定'
    before=load_policy(ROOT/'config/acceptance/verification-policy-ag06-r3.yaml')
    after=load_policy(policy_path)
    old_task=load_task_manifest(ROOT/'config/acceptance/tasks/ag06-latency-resources-r3.yaml',ROOT/'config/acceptance/task-manifest.schema.yaml',before)
    new_task=load_task_manifest(task_path,ROOT/'config/acceptance/task-manifest.schema.yaml',after)
    assert set(old_task.mandatory_actions)==set(new_task.mandatory_actions)
    assert all(after.actions[key]==value for key,value in before.actions.items() if 'ag06' not in key)
