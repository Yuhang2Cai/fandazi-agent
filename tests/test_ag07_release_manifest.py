"""AG07发布清单拒绝测试：版本、产物、配置和目标身份在任何变更前固定。"""
import copy
import hashlib
import importlib
from pathlib import Path
import pytest


def api():
    """指定缺少发布验证器的红测，不把依赖或命令失败算作预期断言。"""
    assert Path('operations/release_manifest.py').exists(), '缺少配对发布验证器'
    return importlib.import_module('operations.release_manifest')


def fixture(tmp_path):
    """只创建合成产物，不宣称这些字节可以运行；真实构建证明另由冻结产物提供。"""
    artifacts={}
    for role,extension in [('agent','zip'),('spring','jar')]:
        file=tmp_path/(role+'.'+extension);file.write_bytes(('synthetic-'+role).encode())
        artifacts[role]=dict(file=file.name,sha256=hashlib.sha256(file.read_bytes()).hexdigest(),size=file.stat().st_size)
    sources={role:dict(commit='a'*40,tree='b'*40) for role in ('agent','spring')}
    flags={role:dict(task_lifecycle=True,goal_recovery=False,admission=True) for role in sources}
    targets={role:dict(owner='ag07-20261027',name='ag07-'+role,host='127.0.0.1',
                port=18074 if role=='agent' else 18073,replicas=1,identity=role+'-owned-instance') for role in sources}
    manifest=dict(schema_version=1,release_id='candidate-r1',previous_release='ag06-stable',owner='ag07-20261027',
        sources=sources,artifacts=artifacts,contracts_sha256='c'*64,config_sha256='d'*64,flags=flags,
        migrations={'agent':[],'spring':[]},runtime=dict(python='3.13.5',jdk='21.0.8',images={'mysql':'sha256:'+'e'*64}),
        secret_names=['DB_PASSWORD','AGENT_INTERNAL_TOKEN'],targets=targets)
    observed=dict(artifact_root=str(tmp_path.resolve()),sources=copy.deepcopy(sources),targets=copy.deepcopy(targets),
        contracts_sha256='c'*64,config_sha256='d'*64,migrations=copy.deepcopy(manifest['migrations']),
        runtime=copy.deepcopy(manifest['runtime']),flags=copy.deepcopy(flags),secret_presence={'DB_PASSWORD':True,'AGENT_INTERNAL_TOKEN':True},
        previous_release='ag06-stable')
    return manifest,observed


def test_checked_plan_is_immutable_and_artifacts_are_verified(tmp_path):
    """校验成功不能被之后修改的输入改变，实际文件变化也必须重新拒绝。"""
    m,o=fixture(tmp_path);module=api();checked=module.validate_release(m,o)
    m['release_id']='changed'
    assert checked.manifest()['release_id']=='candidate-r1'
    assert checked.manifest()['artifacts']['agent']['size']>0
    (tmp_path/'agent.zip').write_bytes(b'tampered')
    with pytest.raises(ValueError):module.validate_release(checked.manifest(),o)


@pytest.mark.parametrize('change',[
    'sha','path','other_owner','replicas','flags','contracts','migration','secret','extra','baseline'])
def test_invalid_pair_never_returns_executable_plan(tmp_path,change):
    """错版、错配或缺秘密仅拒绝，不返回半个服务的有效部署计划。"""
    m,o=fixture(tmp_path);module=api()
    if change=='sha':m['artifacts']['agent']['sha256']='0'*64
    elif change=='path':m['artifacts']['spring']['file']='../spring.jar'
    elif change=='other_owner':o['targets']['spring']['owner']='other-task'
    elif change=='replicas':m['targets']['agent']['replicas']=2
    elif change=='flags':m['flags']['spring']['goal_recovery']=True
    elif change=='contracts':o['contracts_sha256']='0'*64
    elif change=='migration':m['migrations']['spring']=[dict(path='new.sql',sha256='0'*64)]
    elif change=='secret':o['secret_presence']['DB_PASSWORD']=False
    elif change=='extra':m['command']='arbitrary executable'
    else:o['previous_release']='before-lock-fix'
    with pytest.raises(ValueError):module.validate_release(m,o)


@pytest.mark.parametrize('field,value',[('targets',{'agent':None,'spring':None}),
    ('secret_names',[{}]),('artifact_root',None)])
def test_malformed_input_has_stable_rejection(tmp_path,field,value):
    """外部JSON的类型错误必须在只读预检中归一拒绝，不泄漏TypeError或路径内部错误。"""
    m,o=fixture(tmp_path)
    if field=='artifact_root':o[field]=value
    else:
        m[field]=value
        if field=='targets':o[field]=value
    with pytest.raises(ValueError):api().validate_release(m,o)


def test_flags_must_match_actual_launch_configuration(tmp_path):
    """清单自洽不代表启动变量正确；观察缺失或与清单不符时必须拒绝。"""
    m,o=fixture(tmp_path)
    o['flags']=copy.deepcopy(m['flags']);o['flags']['spring']['admission']=False
    with pytest.raises(ValueError):api().validate_release(m,o)
