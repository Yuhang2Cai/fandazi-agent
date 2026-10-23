"""AG06固定动作派发：承接验收v2的受信ID和证据目录，禁止任意shell或伪通过。"""
from pathlib import Path
import json
import os
import subprocess
import sys
import time
from tests.ag06_performance.manifest import load_manifest
from tests.ag06_performance.runner import _configuration,freeze_sources,run_diagnostic,run_matrix
from tests.ag05_evaluation.performance import _atomic_json

ACTION_MODES={
    "preflight.ag06-runtime":"preflight","live.ag06-safety":"safety",
    "quality.ag06-regression":"quality","performance.ag06-local":"local",
    "performance.ag06-online":"matrix","build.ag06-isolated":"build",
    "delivery.ag06-close":"close",
}
"""仅列出版本化策略允许的阶段，任务文件不能自行添加可执行命令。"""

def _isolate(root,evidence):
    """从精确提交导出独立Agent源码，再在该目录编译及导入，不依赖工作区隐式文件。"""
    import shutil,zipfile
    commit=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    # 固定使用工作树外目录；历史短路径是其他开发仓库的junction，不能在那里修改构建源码。
    destination=Path("C:/ag06-build/close")/(commit[:12]+"-"+str(time.time_ns()))
    destination.mkdir(parents=True,exist_ok=False)
    archive=evidence/"source.zip"
    subprocess.run(["git","-C",str(root),"archive","--format=zip","-o",str(archive),commit],check=True,capture_output=True)
    with zipfile.ZipFile(archive) as source:source.extractall(destination)
    # 归档源码可追溯；归档文件只占临时空间，展开后删除本任务刚创建的zip。
    archive.unlink()
    environment={**os.environ,"PYTHONPATH":str(destination)+os.pathsep+os.getenv("PYTHONPATH","")}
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
            from tests.ag06_performance.local import run_local
            result=run_local(manifest_path,freeze,output)
        else:result=run_matrix(manifest_path,freeze,output)
    elif mode=="build":
        result=_isolate(root,evidence)
    elif mode=="safety":
        # 真实安全组在06实现并亲跑；文件尚不存在时pytest必须失败，不能跳过或构造通过报告。
        completed=subprocess.run([sys.executable,"-m","pytest","tests/test_ag06_safety_live.py","-q","-ra",
            "--basetemp="+str(evidence/"pytest")],cwd=root,capture_output=True)
        (evidence/"safety.log").write_bytes(completed.stdout+completed.stderr)
        result={"status":"passed" if completed.returncode==0 else "failed","exit_code":completed.returncode}
    else:
        checked=subprocess.run(["git","diff","--check"],cwd=root,capture_output=True)
        result={"status":"passed" if checked.returncode==0 else "failed","exit_code":checked.returncode,
                "scope":"交付差异与清单核对；全部必需证据仍由验收v2 finalize另外闭合"}
    _atomic_json(output,result)
    print(json.dumps({"action":action_id,"status":result["status"],"evidence":str(evidence)}))
    return 0 if result["status"] in {"passed","observed"} and result.get("score",{}).get("candidate_passed",True) else 4
