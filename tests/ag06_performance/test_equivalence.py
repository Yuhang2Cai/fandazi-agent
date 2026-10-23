"""投影等价门控：真实双源探针、完整依赖及运行时身份，不接受上传的豁免布尔值。"""
from copy import deepcopy
import importlib
import importlib.util
from pathlib import Path
import json
import pytest

ROOT=Path(__file__).resolve().parents[2]


def api():
    """用指定缺功能断言建立红测，避免把缺文件导入错误当行为失败。"""
    assert importlib.util.find_spec('tests.ag06_performance.equivalence') is not None,'缺少受信投影等价门控'
    return importlib.import_module('tests.ag06_performance.equivalence')


def sources(tmp_path):
    """从实际项目文件创建两个规范归档形态；只在测试夹具中明确物化LF。"""
    module=api();inputs=module.projection_input_identity()
    roots=[tmp_path/'control',tmp_path/'candidate']
    for root in roots:
        for name in inputs['baseline_files']:
            target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes((ROOT/name).read_bytes().replace(b'\r\n',b'\n'))
    return module,inputs,*roots


def test_actual_probes_verify_both_origins_runtime_and_inputs(tmp_path):
    """真正从两个目标根导入并投影，不能用相等字符串或伪造passed代替依赖证明。"""
    module,inputs,control,candidate=sources(tmp_path)
    # 无关任务模块可以不同；只有实际投影闭包有权决定本局部指标的适用性。
    (candidate/'conversation/task_store.py').write_bytes(b'value = 99\n')
    proof=module.verify_projection_equivalence(control,candidate,module.runtime_request(tmp_path/'proof'),inputs)
    assert proof['status']=='equivalent'
    assert len(proof['project_files'])>=21 and proof['runtime_file_count']>0
    assert proof['input_events']==[20,100,500]
    assert proof['relative_status']=='not_applicable'


@pytest.mark.parametrize('damage',['candidate','both','dependency','contract','runtime_request','input'])
def test_missing_or_changed_evidence_cannot_waive_relative_gate(tmp_path,damage):
    """顶层、深依赖、契约、双方同时篡改基线或伪运行时/输入都必须拒绝。"""
    module,inputs,control,candidate=sources(tmp_path)
    runtime=module.runtime_request(tmp_path/'proof')
    if damage in ('candidate','both'):
        (candidate/'conversation/store.py').write_bytes(b'value = 1\n')
        if damage=='both':(control/'conversation/store.py').write_bytes(b'value = 1\n')
    elif damage=='dependency':(candidate/'conversation/summary.py').write_bytes(b'value = 1\n')
    elif damage=='contract':next((candidate/'config/contracts').rglob('*.yaml')).write_bytes(b'value: 1\n')
    elif damage=='runtime_request':runtime['uploaded_proof']={'status':'equivalent'}
    else:inputs['events']=[20,100]
    with pytest.raises(ValueError):module.verify_projection_equivalence(control,candidate,runtime,inputs)


@pytest.mark.parametrize('damage',['file_digest','file_origin','missing_file','input_result','python'])
def test_runtime_comparison_rejects_digest_origin_or_input_drift(damage):
    """比较实际探针记录的边界，单独验证包文件摘要、来源和实际投影结果不能漂移。"""
    module=api()
    first={'runtime_files':{'C:/runtime/pkg.py':'a'*64},'python':{'sha256':'b'*64,'version':'3.13'},
           'input_results':{'20':'c'*64,'100':'d'*64,'500':'e'*64},'gc_enabled':True,'hash_seed_policy':None}
    second=deepcopy(first)
    if damage=='file_digest':second['runtime_files']['C:/runtime/pkg.py']='f'*64
    elif damage=='file_origin':second['runtime_files']={'D:/other/pkg.py':'a'*64}
    elif damage=='missing_file':second['runtime_files']={}
    elif damage=='input_result':second['input_results']['100']='f'*64
    else:second['python']['sha256']='f'*64
    with pytest.raises(ValueError):module.compare_runtime_records(first,second)


@pytest.mark.parametrize('damage',['python','gc'])
def test_equal_but_incomplete_runtime_records_are_not_proof(damage):
    """双方都缺解释器或都关闭GC也不能靠字典相等获得等价资格。"""
    module=api()
    record={'runtime_files':{'C:/runtime/pkg.py':'a'*64},'python':{'sha256':'b'*64,'version':'3.13'},
            'input_results':{'20':'c'*64,'100':'d'*64,'500':'e'*64},'gc_enabled':True,'hash_seed_policy':None}
    if damage=='python':record['python']={}
    else:record['gc_enabled']=False
    with pytest.raises(ValueError):module.compare_runtime_records(record,deepcopy(record))


def test_probe_cannot_omit_actual_project_module_origins(tmp_path):
    """项目来源完全缺失时，即使解释器与结果相等，也必须在获得豁免前拒绝。"""
    module=api()
    assert hasattr(module,'validate_probe_record'),'缺少实际项目加载来源的完整性门控'
    record={'status':'observed','source':str(tmp_path),'model_calls':0,'business_writes':0,'project_files':{}}
    with pytest.raises(ValueError):module.validate_probe_record(record,tmp_path,{})
