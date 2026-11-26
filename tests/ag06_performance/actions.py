"""AG06固定动作派发：承接验收v2的受信ID和证据目录，禁止任意shell或伪通过。"""
from pathlib import Path
import json
import os
import subprocess
import sys
import time
import hashlib
import xml.etree.ElementTree as ET
from tests.ag06_performance.manifest import load_manifest
from tests.ag06_performance.runner import _configuration,export_source,freeze_sources,run_diagnostic,run_matrix
from tests.ag05_evaluation.performance import _atomic_json

ACTION_MODES={
    "preflight.ag06-runtime":"preflight","live.ag06-safety":"safety",
    "quality.ag06-regression":"quality","performance.ag06-local":"local",
    "performance.ag06-online":"matrix","build.ag06-isolated":"build",
    "delivery.ag06-close":"close",
}
"""仅列出版本化策略允许的阶段，任务文件不能自行添加可执行命令。"""

def _safety(root,evidence):
    """先固定44个真实测试身份，再执行并核JUnit；退出0、空报告或跳过均不能伪通过。"""
    source_paths=['tests/test_ag06_safety_live.py','tests/ag06_performance/safety_support.py',
        'tests/fixtures/ag06-latency-resources/safety-cases.yaml',
        'tests/fixtures/ag06-latency-resources/safety-clarification-r2.yaml','service/recommendation.py']
    # 共享入口和夹具也属于本轮输入，不能只固定一个测试文件而漏掉执行器/模型/存储依赖漂移。
    source_paths=sorted(set(source_paths)|{path.relative_to(root).as_posix()
        for directory in ('service','conversation','intent','dag','goals','config','tests')
        for suffix in ('*.py','*.yaml') for path in (root/directory).rglob(suffix)})
    before={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in source_paths}
    environment={**os.environ,'AG06_SAFETY_ATTEMPT':'action-'+evidence.name,
        'AG06_TELEMETRY_PATH':str(evidence/'trace-{pid}.jsonl'),'AG06_STAGE_METRICS_ENABLED':'true'}
    common=[sys.executable,'-m','pytest','tests/test_ag06_safety_live.py']
    collected=subprocess.run([*common,'--collect-only','-q'],cwd=root,env=environment,capture_output=True)
    (evidence/'collection.log').write_bytes(collected.stdout+collected.stderr)
    expected=set()
    for line in collected.stdout.decode('utf-8',errors='replace').splitlines():
        if line.startswith('tests/test_ag06_safety_live.py::'):
            parts=line.strip().split('::');expected.add(('.'.join(['tests.test_ag06_safety_live',*parts[1:-1]]),parts[-1]))
    result={'status':'failed','expected_cases':44,'observed_cases':0,'source_sha256':before,'blocking_failures':[]}
    if collected.returncode or len(expected)!=44:
        result['blocking_failures']=['safety_collection_incomplete'];return result
    junit=evidence/'safety.xml'
    completed=subprocess.run([*common,'-q','-x','-ra','--junitxml='+str(junit),
        '--basetemp='+str(evidence/'pytest')],cwd=root,env=environment,capture_output=True)
    (evidence/'safety.log').write_bytes(completed.stdout+completed.stderr);result['exit_code']=completed.returncode
    if completed.returncode:result['blocking_failures'].append('safety_command_failed')
    try:
        cases=list(ET.parse(junit).getroot().iter('testcase'))
        observed=[(case.get('classname'),case.get('name')) for case in cases];result['observed_cases']=len(cases)
        if len(observed)!=44 or len(set(observed))!=44 or set(observed)!=expected:
            result['blocking_failures'].append('safety_case_identity_incomplete')
        if any(case.find(kind) is not None for case in cases for kind in ('skipped','failure','error')):
            result['blocking_failures'].append('safety_case_not_passed')
        result['junit_sha256']=hashlib.sha256(junit.read_bytes()).hexdigest()
    except (OSError,ET.ParseError):result['blocking_failures'].append('safety_junit_missing_or_invalid')
    after={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in source_paths}
    if after!=before:result['blocking_failures'].append('safety_source_drift')
    if not result['blocking_failures']:result['status']='passed'
    return result

def _isolate(root,evidence):
    """从精确提交导出独立Agent源码，再在该目录编译及导入，不依赖工作区隐式文件。"""
    commit=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    # 固定使用工作树外目录；历史短路径是其他开发仓库的junction，不能在那里修改构建源码。
    destination=Path("C:/ag06-build/close")/(commit[:12]+"-"+str(time.time_ns()))
    export_source(root,commit,destination,evidence/'source-identity.json')
    config=json.loads(_configuration().read_text(encoding='utf-8'))
    # 两个固定第三方依赖目录足够；继承父进程PYTHONPATH可能掩盖未交付源码。
    environment={**os.environ,"PYTHONPATH":os.pathsep.join([str(destination),config['python_deps'],config['context_python_deps']])}
    compiled=subprocess.run([sys.executable,"-m","compileall","-q","service","conversation","intent","dag","goals"],
        cwd=destination,env=environment,capture_output=True)
    imported=subprocess.run([sys.executable,"-c","from service.app import create_app; from service.providers import build_engine"],
        cwd=destination,env=environment,capture_output=True)
    (evidence/"build.log").write_bytes(compiled.stdout+compiled.stderr+imported.stdout+imported.stderr)
    return {"status":"passed" if compiled.returncode==imported.returncode==0 else "failed",
            "commit":commit,"source":str(destination),"compile_exit":compiled.returncode,"import_exit":imported.returncode}

def run_action(action_id,manifest_path):
    """按固定动作运行并输出真实产物；未知ID、候选和注册者不符立即拒绝。"""
    if action_id not in ACTION_MODES:
        raise ValueError("AG06动作未注册")
    registered=os.getenv("ACCEPTANCE_ACTION_ID")
    if registered and registered!=action_id:
        raise ValueError("AG06动作身份与执行器不一致")
    load_manifest(manifest_path)
    root=Path(__file__).resolve().parents[2]
    evidence=Path(os.getenv("ACCEPTANCE_EVIDENCE_ROOT",str(root/".runtime/acceptance/ag06-latency-resources"))).resolve()
    evidence=evidence/"artifacts"/action_id/str(time.time_ns());evidence.mkdir(parents=True,exist_ok=False)
    output=evidence/"result.json";mode=ACTION_MODES[action_id]
    if mode=="preflight":
        from tests.task_online_support import OnlineTaskEnvironment
        owner=OnlineTaskEnvironment(_configuration(),"ag06-preflight-"+str(time.time_ns()))
        try:
            owner.start();result={"status":"passed","database":owner.bridge("database"),
                "agent_source":str(owner.root),"processes":[p.starts for p in owner.processes],"model_requests":0}
        finally:owner.close()
    elif mode=="quality":
        from tests.ag06_performance.regression import run_regression
        result=run_regression(manifest_path,output)
    elif mode in {"local","matrix"}:
        freeze=evidence/"freeze.json"
        config=json.loads(_configuration().read_text(encoding="utf-8"))
        freeze_sources(manifest_path,root,Path(config["phone"]),freeze)
        if mode=="local":
            # r4局部动作与CLI共用新有限范围入口，旧清单仍走原路径。
            if load_manifest(manifest_path)['schema_version']=='ag06-performance-r4':
                from tests.ag06_performance.local_r4 import run_local
            else:
                from tests.ag06_performance.local import run_local
            result=run_local(manifest_path,freeze,output)
        else:result=run_matrix(manifest_path,freeze,output)
    elif mode=="build":
        result=_isolate(root,evidence)
    elif mode=="safety":
        result=_safety(root,evidence)
    else:
        checked=subprocess.run(["git","diff","--check"],cwd=root,capture_output=True)
        result={"status":"passed" if checked.returncode==0 else "failed","exit_code":checked.returncode,
                "scope":"交付差异与清单核对；全部必需证据仍由验收v2 finalize另外闭合"}
    _atomic_json(output,result)
    print(json.dumps({"action":action_id,"status":result["status"],"evidence":str(evidence)}))
    return 0 if result["status"] in {"passed","observed"} and result.get("score",{}).get("candidate_passed",True) else 4
