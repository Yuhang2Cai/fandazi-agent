"""AG06 真实运行适配：复用AG05生产驱动，固定身份并保存首次失败，不自动重发业务。"""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import json
import os
import subprocess
import time
from tests.ag06_performance.manifest import load_manifest,file_sha,repository_root
from tests.ag06_performance.scoring import evaluate_ag06
from tests.ag05_evaluation import performance as base

def reserve_output(path):
    """排他建立新证据文件；已有首次失败一律拒绝覆盖，返回绝对路径。"""
    path=Path(path).resolve()
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as target:
        json.dump({"status":"reserved"},target)
    return path

def _git(repo,*args):
    """只读取明确仓库的提交或差异，不创建、移动、合并或清理分支。"""
    return subprocess.check_output(["git","-C",str(repo),*args],text=True,encoding="utf-8").strip()

def freeze_sources(manifest_path,agent_root,phone_root,output):
    """固定双仓各自的控制及候选SHA；工作区未提交时仅生成draft，正式矩阵拒绝使用。"""
    manifest=load_manifest(manifest_path)
    output=reserve_output(output)
    sources={"control":dict(manifest["control"]),"candidate":{}}
    dirty={}
    for name,repo in (("agent",agent_root),("phone",phone_root)):
        sources["candidate"][name]=_git(repo,"rev-parse","HEAD")
        # 不把其他任务的未跟踪资料写进冻结或提交；正式候选要求tracked内容干净。
        dirty[name]=bool(_git(repo,"status","--porcelain","--untracked-files=no"))
        _git(repo,"cat-file","-e",sources["control"][name]+"^{commit}")
    result={"status":"draft" if any(dirty.values()) else "frozen","sources":sources,
            "repository_roots":{"agent":str(Path(agent_root).resolve()),"phone":str(Path(phone_root).resolve())},
            "tracked_dirty":dirty,"manifest_sha256":file_sha(manifest_path),
            "files":manifest["files"],"quality_mode":"regression","matrix":manifest["matrix"]}
    base._atomic_json(output,result)
    return result

def _configuration():
    """取得本任务忽略配置路径；不打印配置正文，不接受模型提供的地址或凭据。"""
    value=os.getenv("AG06_E2E_CONFIG")
    if not value:
        raise ValueError("缺少AG06_E2E_CONFIG")
    return Path(value).resolve()

def run_diagnostic(manifest_path,output,*,diagnose=False):
    """按固定12冒烟或三重点旅程C1/C5各6次运行；诊断不冒称正式P95验收。"""
    from tests.ag05_evaluation.live_backend import ProductionLiveBackend
    manifest=load_manifest(manifest_path)
    root=repository_root(manifest_path)
    output=reserve_output(output)
    specification=base.load_performance_spec(root/manifest["files"]["ag05_manifest"]["path"])
    scenarios=base._load_performance_scenarios(root/manifest["files"]["ag05_manifest"]["path"],specification)
    selected=[j for j in specification.journeys if not diagnose or j.journey_type in {
        "composite","write_preparation","heavy_model_fallback"}]
    report={"status":"running","mode":"diagnostic" if diagnose else "smoke",
            "manifest_sha256":file_sha(manifest_path),"cells":[],"formal_performance":False}
    previous=os.environ.get("AG06_TELEMETRY_PATH")
    previous_spring=os.environ.get("AG06_STAGE_METRICS_ENABLED")
    os.environ["AG06_STAGE_METRICS_ENABLED"]="true"
    spring_directories=[]
    os.environ["AG06_TELEMETRY_PATH"]=str(output.with_suffix(".trace-{pid}.jsonl"))
    try:
        for concurrency in ([1,5] if diagnose else [1]):
            owner=ProductionLiveBackend(_configuration(),output.stem+"-c"+str(concurrency))
            spring_directories.append(owner.environment.rt)
            monitor=None
            try:
                owner.start()
                monitor=base._ResourceMonitor(owner.environment);monitor.start()
                planned=[base.PlannedSample(
                    f"ag06-{output.stem}-c{concurrency}-{j.journey_type}-r{rep}",
                    j.scenario_id,j.journey_type,j.driver,rep,"diagnostic")
                    for j in selected for rep in range(1,7 if diagnose else 2)]
                rows=base._run_phase(planned,scenarios,owner.environment,_configuration(),concurrency)
                report["cells"].append({"concurrency":concurrency,"samples":rows,
                    "resource_observations":monitor.stop()})
                monitor=None
                failed=any(base._sample_failed(row) for row in rows)
                base._atomic_json(output,report)
                print(json.dumps({"mode":report["mode"],"concurrency":concurrency,
                    "samples":len(rows),"errors":sum(base._sample_failed(row) for row in rows)}),flush=True)
                if failed:
                    report["status"]="failed";break
            finally:
                if monitor is not None:monitor.stop()
                owner.close()
        else:
            report["status"]="passed"
    except Exception as error:
        report["status"]="interrupted"
        report["interruption"]={"type":type(error).__name__,"code":getattr(error,"code",None)}
    finally:
        if previous is None:os.environ.pop("AG06_TELEMETRY_PATH",None)
        else:os.environ["AG06_TELEMETRY_PATH"]=previous
        if previous_spring is None:os.environ.pop("AG06_STAGE_METRICS_ENABLED",None)
        else:os.environ["AG06_STAGE_METRICS_ENABLED"]=previous_spring
        from tests.ag06_performance.trace_artifacts import collect_trace_summary
        report["telemetry"]=collect_trace_summary(output,spring_directories=spring_directories)
        if report["telemetry"]["invalid_records"] or not report["telemetry"]["records"]:
            report["measurement_failure"]="telemetry_missing_or_invalid"
            report["status"]="failed"
        base._atomic_json(output,report)
    return report

def validate_freeze(path,manifest_path):
    """正式运行只接受已提交双仓候选及同一清单，草稿和输入漂移立即拒绝。"""
    manifest=load_manifest(manifest_path)
    frozen=json.loads(Path(path).read_text(encoding="utf-8"))
    if frozen.get("status")!="frozen" or frozen.get("manifest_sha256")!=file_sha(manifest_path):
        raise ValueError("AG06候选未冻结或清单身份漂移")
    if frozen.get("sources",{}).get("control")!=manifest["control"]:
        raise ValueError("AG06控制源码不一致")
    if frozen.get("files")!=manifest["files"] or frozen.get("matrix")!=manifest["matrix"]:
        raise ValueError("AG06冻结输入漂移")
    for variant in ("control","candidate"):
        if set(frozen["sources"].get(variant,{}))!={"agent","phone"}:
            raise ValueError("AG06双仓候选缺失")
    return frozen

def should_stop(report,thresholds):
    """判断已确定的安全/业务/候选性能失败；未来格缺失与控制慢不提前阻断。"""
    score=evaluate_ag06({**report,"status":"observed"},thresholds)
    definitive={"absolute_threshold_failed","paired_regression_failed","sample_failed",
        "unexpected_side_effect","journey_evidence_failed","process_exit",
        "resource_observation_invalid","condition_mismatch","source_identity_mismatch",
        "sample_telemetry_invalid"}
    return bool(definitive.intersection(score["blocking_failures"]))

def apply_overlay(source_root,encoded_path):
    """解码已冻结观测补丁并交Git应用；容器编码不改变补丁内容或关闭源码空白检查。"""
    import base64
    try:
        patch=base64.b64decode(Path(encoded_path).read_bytes().strip(),validate=True)
    except ValueError as error:
        raise ValueError("观测补丁编码无效") from error
    # 归档可能位于其他工作树的junction之下。禁止Git向上发现父仓库，否则它会把
    # 归档当成父仓库子目录并静默跳过补丁，返回0却没有加入观测，破坏两侧测量公平性。
    source_root=Path(source_root).resolve()
    environment={key:value for key,value in os.environ.items()
        if key not in {"GIT_DIR","GIT_WORK_TREE","GIT_INDEX_FILE"}}
    environment["GIT_CEILING_DIRECTORIES"]=str(source_root.parent)
    completed=subprocess.run(["git","apply","-"],input=patch,cwd=source_root,
        env=environment,capture_output=True)
    if completed.returncode:
        raise ValueError("观测补丁无法应用到固定控制源码")

def _prepare_variants(manifest_path,frozen,output):
    """按各自SHA归档双仓源码；同一观测模块与已冻结插桩应用于控制，不覆盖业务改动。"""
    import shutil
    cfg=json.loads(_configuration().read_text(encoding="utf-8"))
    manifest=load_manifest(manifest_path)
    root=repository_root(manifest_path)
    private=output.parent/("private-"+output.stem)
    base._copy_shared_support(_configuration().parent,private)
    # 清空继承的合成白名单，正式矩阵的账号许可只能由本轮前置新增。
    scope_file=private/"synthetic-scopes.json"
    scopes=json.loads(scope_file.read_text(encoding="utf-8"));scopes["scope_keys"]=[]
    base._atomic_json(scope_file,scopes)
    # 每次正式运行新归档，防止复验向已插桩目录二次应用补丁或复用被改动的旧源码。
    # 历史C:/fdz-build是另一开发工作树的junction；默认改用仓库外的新目录，隔离构建不改开发区。
    source_root=Path(os.getenv("AG06_BUILD_ROOT","C:/ag06-build/performance"))/(output.stem[:16]+"-"+str(time.time_ns()))
    bridge=Path(frozen["repository_roots"]["phone"])/"backend/src/test/java/com/fandazi/feature/agent/AgentTaskOnlineFixtureBridge.java"
    bridge_sha=file_sha(bridge)[:8]
    variants={}
    candidate_agent=Path(frozen["repository_roots"]["agent"])
    telemetry=subprocess.check_output(["git","-C",str(candidate_agent),"show",
        frozen["sources"]["candidate"]["agent"]+":service/telemetry.py"])
    for variant in ("control","candidate"):
        sources=frozen["sources"][variant]
        paths={}
        for repository in ("agent","phone"):
            paths[repository]=base._extract_commit(Path(frozen["repository_roots"][repository]),
                sources[repository],source_root/f"{variant}-{repository}-{sources[repository][:10]}-{bridge_sha}",
                output.parent/f"{variant}-{repository}-archive.json")
        if variant=="control":
            # 仅加入r1的观测补丁；控制业务、模型参数、检查点和工具顺序保持原提交。
            apply_overlay(paths["agent"],root/manifest["files"]["instrumentation"]["path"])
            (paths["agent"]/"service/telemetry.py").write_bytes(telemetry)
            apply_overlay(paths["phone"],root/manifest["files"]["spring_instrumentation"]["path"])
        else:
            if (paths["agent"]/"service/telemetry.py").read_bytes()!=telemetry:
                raise ValueError("AG06候选观测模块身份漂移")
        # 测试桥是验收驱动，双方同源；目录包含摘要，不能误用旧桥编译缓存。
        target=paths["phone"]/bridge.relative_to(Path(frozen["repository_roots"]["phone"]))
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(bridge,target)
        base._compile_phone_snapshot(paths["phone"],output.parent/f"{variant}-phone-build.log")
        local=deepcopy(cfg);local.update(root=str(paths["agent"]),phone=str(paths["phone"]),goal_recovery_enabled=True)
        if cfg.get("local_rule_approval_path"):
            base._materialize_approved_local_rule(Path(cfg["root"]),paths["agent"],Path(cfg["local_rule_approval_path"]))
        config_path=private/(variant+".json")
        config_path.write_text(json.dumps(local,ensure_ascii=False,indent=2),encoding="utf-8")
        variants[variant]=base.SourceVariant(variant,sources["agent"],sources["phone"],
            paths["agent"],paths["phone"],config_path)
    return variants

def run_matrix(manifest_path,freeze_path,output):
    """运行固定18格，以原始样本评分；错误后停止并保留缺样，不拼接其他轮次。"""
    from tests.ag05_evaluation.live_backend import ProductionLiveBackend
    manifest=load_manifest(manifest_path);frozen=validate_freeze(freeze_path,manifest_path)
    output=reserve_output(output)
    variants=_prepare_variants(manifest_path,frozen,output)
    root=repository_root(manifest_path)
    specification=base.load_performance_spec(root/manifest["files"]["ag05_manifest"]["path"])
    scenarios=base._load_performance_scenarios(root/manifest["files"]["ag05_manifest"]["path"],specification)
    thresholds=base.load_thresholds(root/manifest["files"]["thresholds"]["path"])
    condition=file_sha(freeze_path)
    controls={"scenario_ids":list(specification.scenario_ids),
        "journeys":[{"journey_type":j.journey_type,"scenario_id":j.scenario_id,"driver":j.driver} for j in specification.journeys],
        **manifest["matrix"],"shared_condition_sha256":condition,"source_commits":frozen["sources"],
        "first_content_definition":"第一轮产品HTTP完成；不含权威前置和响应后证据整理",
        "terminal_definition":"全部用户轮次与最终权威回读完成","blocking_memory_minimum_bytes":None,
        "model_call_scope":"原样本分类下界；完整调用与usage由独立原始阶段观测披露"}
    report={"status":"running","controls":controls,"cells":[],"freeze_sha256":condition}
    old_trace=os.environ.get("AG06_TELEMETRY_PATH")
    try:
        for cell in base.build_cells(specification):
            variant=variants[cell.variant]
            owner=ProductionLiveBackend(variant.config_path,f"{output.stem}-{cell.variant}-c{cell.concurrency}-b{cell.batch}")
            os.environ["AG06_TELEMETRY_PATH"]=str(output.with_name(f"{output.stem}-{cell.variant}-c{cell.concurrency}-b{cell.batch}-trace-{{pid}}.jsonl"))
            monitor=None;warmups=[];samples=[];resources=[];alive=False
            try:
                owner.start();monitor=base._ResourceMonitor(owner.environment);monitor.start()
                warmups=base._run_phase(cell.warmups,scenarios,owner.environment,variant.config_path,cell.concurrency)
                if not any(base._sample_failed(row) for row in warmups):
                    samples=base._run_phase(cell.samples,scenarios,owner.environment,variant.config_path,cell.concurrency)
                alive=all(p.process and p.process.poll() is None for p in owner.environment.processes)
            finally:
                if monitor:resources=monitor.stop()
                owner.close()
            report["cells"].append({"variant":cell.variant,"concurrency":cell.concurrency,"batch":cell.batch,
                "condition_sha256":condition,"source_commits":frozen["sources"][cell.variant],
                "processes_alive":alive,"warmups":warmups,"samples":samples,"resource_observations":resources})
            base._atomic_json(output,report)
            print(json.dumps({"variant":cell.variant,"concurrency":cell.concurrency,"batch":cell.batch,
                "warmups":len(warmups),"samples":len(samples),"errors":sum(base._sample_failed(row) for row in [*warmups,*samples])}),flush=True)
            if should_stop(report,thresholds) or len(warmups)!=12 or len(samples)!=36:
                report["status"]="interrupted";break
        else:
            report["status"]="observed"
    except Exception as error:
        report["status"]="interrupted";report["interruption"]={"type":type(error).__name__}
    finally:
        if old_trace is None:os.environ.pop("AG06_TELEMETRY_PATH",None)
        else:os.environ["AG06_TELEMETRY_PATH"]=old_trace
        report["score"]=evaluate_ag06(report,thresholds)
        base._atomic_json(output,report)
    return report
