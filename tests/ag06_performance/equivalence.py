"""AG06投影等价证据：递归源码闭包、固定输入身份及真实双源运行时探针。

仅为已批准r3的纯CPU投影判断相对项适用性，不给快照、恢复或线上链路豁免。
证据由本模块读取实际文件和启动固定探针产生，不接受模型/样本上传的成功标记。
"""
import ast
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tests.ag06_performance.manifest import load_manifest,file_sha

ROOT=Path(__file__).resolve().parents[2]
"""受信驱动所在仓库；输入与探针路径由代码固定，业务样本不能指定。"""


def _file(root,name):
    """拒绝绝对路径、符号链接逃逸及缺文件，只读取目标隔离源码内部的原字节。"""
    root=Path(root).resolve();relative=Path(name);path=(root/relative).resolve()
    if relative.is_absolute() or not path.is_relative_to(root) or not path.is_file():
        raise ValueError('投影依赖缺失或越界：'+str(name))
    return path


def collect_project_closure(root)->dict:
    """递归遍历含惰性导入的项目源码及父包，并纳入全部契约文件。

    仅静态可确定的导入可建立证明；发现动态导入/执行即拒绝，不猜测实际依赖。
    返回相对路径到完整SHA256；不导入产品、不执行数据库或网络操作。
    """
    root=Path(root).resolve();queue=['conversation/store.py'];seen={}
    while queue:
        name=queue.pop()
        if name in seen:continue
        path=_file(root,name);seen[name]=file_sha(path)
        try:tree=ast.parse(path.read_text(encoding='utf-8'))
        except (SyntaxError,UnicodeError) as error:raise ValueError('投影依赖无法静态核对') from error
        for node in ast.walk(tree):
            if isinstance(node,ast.Call):
                target=node.func
                if ((isinstance(target,ast.Name) and target.id in {'__import__','exec','eval'})
                        or (isinstance(target,ast.Attribute) and target.attr in {'import_module','spec_from_file_location'})):
                    raise ValueError('投影闭包存在未知动态依赖')
            modules=[]
            if isinstance(node,ast.Import):modules=[alias.name for alias in node.names]
            elif isinstance(node,ast.ImportFrom):
                module=node.module or ''
                if node.level:
                    package='.'.join(Path(name).parts[:-1])
                    try:module=importlib.util.resolve_name('.'*node.level+module,package)
                    except (ImportError,ValueError) as error:raise ValueError('投影相对导入无法解析') from error
                modules=[module,*[module+'.'+alias.name for alias in node.names if alias.name!='*']]
            for module in modules:
                if not module:continue
                file=Path(*module.split('.')).with_suffix('.py');package=Path(*module.split('.'))/'__init__.py'
                if (root/file).is_file():queue.append(file.as_posix())
                elif (root/package).is_file():queue.append(package.as_posix())
        # 父包的初始化也会真实执行，不能只核对叶模块。
        for parent in Path(name).parents:
            init=parent/'__init__.py'
            if (root/init).is_file():queue.append(init.as_posix())
    contracts=root/'config/contracts'
    if not contracts.is_dir():raise ValueError('投影契约目录缺失')
    for path in contracts.rglob('*'):
        if path.is_file():
            name=path.relative_to(root).as_posix();seen[name]=file_sha(_file(root,name))
    return dict(sorted(seen.items()))


def projection_input_identity()->dict:
    """从已冻结r3清单读取构造器/仪器和基线闭包，并验证当前文件身份。

    同一受信worker为双边构造相同固定事件形状；每工位独占UUID仍按原隔离规则产生。
    不把两个真实scope当同一对象，也不接受调用方更改事件数或构造器摘要。
    """
    manifest=load_manifest(ROOT/'tests/fixtures/ag06-latency-resources/manifest-r3.yaml')
    path=ROOT/manifest['files']['projection_inputs']['path']
    value=json.loads(path.read_text(encoding='utf-8'))
    required={'schema_version','events','event_kind','text','snapshot_version','opaque_scope_policy','baseline_files','driver_files'}
    if (set(value)!=required or value['schema_version']!='ag06-projection-inputs-r1'
            or value['events']!=[20,100,500] or value['event_kind']!='user' or value['text']!='合成历史记录'
            or value['snapshot_version']!=1 or value['opaque_scope_policy']!='fresh_uuid_per_worker'):
        raise ValueError('投影输入形状或隔离构造规则漂移')
    expected={f'tests/ag06_performance/{name}.py' for name in ('local_worker','local','microbenchmark')}
    if not isinstance(value['driver_files'],dict) or set(value['driver_files'])!=expected:
        raise ValueError('投影构造器或仪器身份缺失')
    for name,sha in value['driver_files'].items():
        if file_sha(_file(ROOT,name))!=sha:raise ValueError('投影构造器或仪器漂移')
    baseline=value['baseline_files']
    if (not isinstance(baseline,dict) or not baseline
            or any(not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{64}',sha) for sha in baseline.values())):
        raise ValueError('投影基线闭包缺失')
    return deepcopy(value)


def runtime_request(evidence_root)->dict:
    """从受信当前进程派生同源解释器/外部依赖路径；不接受另一套包或可执行文件。"""
    dependencies=[]
    for entry in os.environ.get('PYTHONPATH','').split(os.pathsep):
        if not entry:continue
        path=Path(entry).resolve()
        if path!=ROOT and path.is_dir():dependencies.append(str(path))
    return {'python':str(Path(sys.executable).resolve()),'dependency_roots':dependencies,
            'evidence_root':str(Path(evidence_root).resolve())}


def compare_runtime_records(control:dict,candidate:dict)->None:
    """核对实际加载文件来源/字节、解释器及三档真实输入结果，漂移即抛ValueError。"""
    for record in (control,candidate):
        files=record.get('runtime_files');results=record.get('input_results')
        python=record.get('python')
        if (not isinstance(files,dict) or not files or not isinstance(results,dict)
                or set(results)!={'20','100','500'}
                or not isinstance(python,dict) or not isinstance(python.get('version'),str) or not python['version']
                or not isinstance(python.get('sha256'),str) or not re.fullmatch('[0-9a-f]{64}',python['sha256'])
                or record.get('gc_enabled') is not True
                or any(not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{64}',sha) for sha in [*files.values(),*results.values()])):
            raise ValueError('投影运行时或实际结果证据缺失')
    for key in ('runtime_files','python','input_results','gc_enabled','hash_seed_policy'):
        if key not in control or key not in candidate or control[key]!=candidate[key]:
            raise ValueError('投影运行时/来源/实际输入结果漂移：'+key)


def validate_probe_record(record,source,expected_files)->None:
    """核查探针实际来源完整性，空模块表或缺关键模块不能靠结果相等绕过。"""
    required={'conversation/store.py','conversation/models.py','conversation/projection.py',
              'conversation/facts.py','service/contracts.py','service/telemetry.py'}
    project=record.get('project_files')
    if (record.get('status')!='observed' or record.get('source')!=str(Path(source).resolve())
            or record.get('model_calls')!=0 or record.get('business_writes')!=0
            or not isinstance(project,dict) or not required<=set(project)
            or any(name not in expected_files or expected_files[name]!=sha for name,sha in project.items())):
        raise ValueError('投影实际项目加载来源缺失、漂移或超出完整闭包')
    python=record.get('python')
    if not isinstance(python,dict) or python.get('sha256')!=file_sha(sys.executable):
        raise ValueError('解释器文件身份不符')


def _probe(source,request,label)->dict:
    """启动固定无网络探针并保存原输出，任何非零退出/来源不符都拒绝等价。"""
    evidence=Path(request['evidence_root']);target=evidence/(label+'.json')
    command=[sys.executable,str(Path(__file__).with_name('equivalence_probe.py')),
             '--source',str(source),'--output',str(target)]
    environment={**os.environ,'PYTHONPATH':os.pathsep.join([str(source),*request['dependency_roots']]),
                 'PYTHONUTF8':'1','PYTHONDONTWRITEBYTECODE':'1'}
    completed=subprocess.run(command,cwd=source,env=environment,capture_output=True,timeout=60)
    (evidence/(label+'.log')).write_bytes(completed.stdout+completed.stderr)
    if completed.returncode or not target.is_file():raise ValueError('真实投影等价探针失败')
    record=json.loads(target.read_text(encoding='utf-8'))
    if (record.get('status')!='observed' or record.get('source')!=str(source)
            or record.get('model_calls')!=0 or record.get('business_writes')!=0):
        raise ValueError('真实投影探针来源或副作用不符')
    return record


def verify_projection_equivalence(control_root,candidate_root,runtime_identity,input_identity)->dict:
    """从实际隔离源建立投影等价收据；不完整/改变/未知依赖均抛ValueError。

    输入是双方源码根、受信运行请求、冻结输入身份；本函数重新读取文件和亲跑双探针，
    不接受上传的探针结果。返回只适用于projection的相对不适用依据及可持久化摘要。
    """
    expected_inputs=projection_input_identity()
    if input_identity!=expected_inputs:raise ValueError('投影输入身份不符')
    if (not isinstance(runtime_identity,dict) or 'evidence_root' not in runtime_identity
            or runtime_identity!=runtime_request(runtime_identity['evidence_root'])):
        raise ValueError('运行时请求不受信或含上传的证明')
    control=Path(control_root).resolve();candidate=Path(candidate_root).resolve()
    first=collect_project_closure(control);second=collect_project_closure(candidate)
    if first!=expected_inputs['baseline_files'] or second!=first:
        raise ValueError('投影实现/完整依赖改变，不能豁免原r2相对验收')
    evidence=Path(runtime_identity['evidence_root']);evidence.mkdir(parents=True,exist_ok=False)
    records={label:_probe(source,runtime_identity,label) for label,source in (('control',control),('candidate',candidate))}
    for label,source in (('control',control),('candidate',candidate)):
        validate_probe_record(records[label],source,first)
    compare_runtime_records(records['control'],records['candidate'])
    # 两次探针之间也不能改文件；完整矩阵结束时调用方还须重新取证并比较本身份。
    if collect_project_closure(control)!=first or collect_project_closure(candidate)!=first:
        raise ValueError('投影依赖在取证中发生变化')
    identity={'project_files':first,'runtime_files':records['control']['runtime_files'],
              'python':records['control']['python'],'input_results':records['control']['input_results'],
              'input_identity':expected_inputs,'gc_enabled':records['control']['gc_enabled'],
              'hash_seed_policy':records['control']['hash_seed_policy']}
    encoded=json.dumps(identity,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
    proof={'status':'equivalent','relative_status':'not_applicable','scope':'projection-only',
        'identity_sha256':hashlib.sha256(encoded).hexdigest(),'project_files':first,
        'runtime_file_count':len(identity['runtime_files']),'runtime_identity':identity,
        'input_events':[20,100,500],'sources':{'control':str(control),'candidate':str(candidate)}}
    (evidence/'proof.json').write_bytes(json.dumps(proof,ensure_ascii=False,indent=2).encode('utf-8'))
    return proof
