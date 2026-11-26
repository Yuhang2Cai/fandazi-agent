"""模型启用门槛测试：校验真实已测证据、源码摘要与预算，不能只相信passed布尔。"""
from pathlib import Path
import copy,json,shutil
import pytest

ROOT=Path(__file__).resolve().parents[1]
RELEASE='docs/verification/context-coreference/cc08-release-r6.json'


def test_release_gate_exists_before_any_enablement():
    """缺少可审计启用门槛时禁止自动绑定，不能直接把开关改成可运行。"""
    assert (ROOT/'conversation/quality.py').is_file(),'缺少冻结证据启用校验器'


@pytest.fixture
def gate():
    """延迟导入，让首次失败指向明确缺失模块，不把ImportError冒充预期红测。"""
    if not (ROOT/'conversation/quality.py').is_file():pytest.skip('红测阶段尚未实现门槛')
    from conversation.quality import validate_release
    return validate_release


def test_measured_release_accepts_exact_policy_and_profile(gate):
    """实测新留出达到门槛且所有SHA匹配才返回受控profile和阈值；不调用任何模型。"""
    value=gate(ROOT,RELEASE)
    assert value['threshold']==.98 and value['profile']['model']=='qwen-plus-2025-12-01'
    assert value['heldout']['binding_accuracy']['numerator']==54 and value['heldout']['coverage']['numerator']==45


@pytest.mark.parametrize('case',['source','report','gold','policy','path','diagnostic','fake_pass'])
def test_tampered_or_replayed_release_fails_closed(gate,tmp_path,case):
    """逐项篡改副本，拒绝版本变动、报告/答案变动、路径逃逸或将失败诊断伪装为通过。"""
    release=json.loads((ROOT/RELEASE).read_text(encoding='utf-8'))
    names=set(release['files'])|set(json.loads((ROOT/release['policy_ref']).read_text(encoding='utf-8'))['policy']['files'])-{'config'}
    for name in names:
        destination=tmp_path/name;destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,destination)
    target=tmp_path/RELEASE;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(release),encoding='utf-8')
    if case=='source':(tmp_path/'conversation/model_resolver.py').write_text('已更改源码',encoding='utf-8')
    elif case in {'report','gold','policy'}:
        name={'report':release['heldout_ref'],'gold':release['dataset_root']+'/heldout.yaml','policy':release['policy_ref']}[case]
        with (tmp_path/name).open('a',encoding='utf-8') as handle:handle.write(' ')
    elif case=='path':
        release['heldout_ref']='../outside.json';target.write_text(json.dumps(release),encoding='utf-8')
    else:
        # 管理员更新文件摘要也不能绕过语义校验，重放用途和失败指标须独立核对。
        import hashlib
        name=release['heldout_ref'];data=json.loads((tmp_path/name).read_text(encoding='utf-8'))
        if case=='diagnostic':data['heldout_role']='diagnostic_replay'
        else:data['rows'][0]['result']={'status':'resolved','bindings':[{'resource_type':'store','resource_id':'foreign','excluded':False}]};data['metrics']['passed']=True
        (tmp_path/name).write_text(json.dumps(data),encoding='utf-8');release['files'][name]=hashlib.sha256((tmp_path/name).read_bytes()).hexdigest()
        target.write_text(json.dumps(release),encoding='utf-8')
    with pytest.raises(ValueError):gate(tmp_path,RELEASE)
