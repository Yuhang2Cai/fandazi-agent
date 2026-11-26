"""AG06 真实运行适配：复用AG05生产驱动，固定身份并保存首次失败，不自动重发业务。"""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import json
import hashlib
import io
import os
import subprocess
import tarfile
import time
from tests.ag06_performance.manifest import load_manifest,file_sha,repository_root
from tests.ag06_performance.scoring import evaluate_ag06
from tests.ag06_performance.resources import ResourceMonitor
from tests.ag06_performance.preparation import PreparationEnvironment
from tests.ag06_performance.completion import verify_completed_turns
from tests.ag06_performance.phase import run_phase
from tests.ag06_performance.control_baseline import CORRECTED,make_control_correction_binding,validate_control_correction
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

def export_source(repo,revision,destination,log_path):
    """导出精确提交或Git树并逐blob校验；已有目录拒绝覆盖，异常保留导出现场。

    Windows默认autocrlf可能改变archive字节，因此显式关闭转换。此边界不读取
    工作区未提交内容，也不复用未经校验的旧目录；返回独占隔离源码目录。
    """
    destination=Path(destination).resolve();destination.mkdir(parents=True,exist_ok=False)
    tree=_git(repo,'rev-parse',revision+'^{tree}')
    archive=subprocess.check_output(['git','-C',str(repo),'-c','core.autocrlf=false','archive',tree])
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:source.extractall(destination,filter='data')
    # 用完整Git对象摘要核对归档，不能只选几个入口或规范化文本后声称源码一致。
    entries=subprocess.check_output(['git','-C',str(repo),'ls-tree','-r','-z',tree]).split(b'\0')
    identities={}
    for entry in entries:
        if not entry:continue
        metadata,name=entry.split(b'\t',1);mode,kind,blob=metadata.split()
        if kind!=b'blob' or mode not in {b'100644',b'100755'}:raise ValueError('隔离源码含未支持的链接或嵌套仓库')
        relative=name.decode('utf-8');target=destination/relative
        if not target.resolve().is_relative_to(destination):raise ValueError('隔离源码路径越界')
        raw=target.read_bytes();actual=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        if actual!=blob.decode():raise ValueError('归档字节不等于Git blob：'+relative)
        identities[relative]=actual
    base._atomic_json(Path(log_path),{'status':'passed','revision':revision,'tree':tree,
        'source':str(destination),'canonical_git_blobs':len(identities),'git_blob_ids':identities,
        'archive_sha256':hashlib.sha256(archive).hexdigest(),'core_autocrlf':False})
    return destination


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
    if 'local_measurement' in manifest:
        # 将统计策略写入证据身份，不能只凭同名r2文件或相近提交推断测量口径。
        result['local_measurement']=deepcopy(manifest['local_measurement'])
    if 'projection_relative_mode' in manifest:
        # 适用范围是本次用户批准的版本化标准，不能由任一原始样本自行上报。
        result['projection_relative_mode']=manifest['projection_relative_mode']
    if 'recovery_relative_mode' in manifest:
        # r4只追加受理相对项适用范围；不继承旧冻结或由样本提交豁免标记。
        result['recovery_relative_mode']=manifest['recovery_relative_mode']
    if manifest['control']['agent']==CORRECTED:
        # 新对照的正式与v2入口共用同一授权/全树门控，不能绕过另写的冻结脚本。
        result['control_correction_authorization']=make_control_correction_binding(agent_root,manifest)
        validate_control_correction(result,manifest)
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
            owner=ProductionLiveBackend(_configuration(),output.stem+"-c"+str(concurrency),environment_factory=PreparationEnvironment)
            spring_directories.append(owner.environment.rt)
            monitor=None
            try:
                owner.start()
                monitor=ResourceMonitor(owner.environment);monitor.start()
                planned=[base.PlannedSample(
                    f"ag06-{output.stem}-c{concurrency}-{j.journey_type}-r{rep}",
                    j.scenario_id,j.journey_type,j.driver,rep,"diagnostic")
                    for j in selected for rep in range(1,7 if diagnose else 2)]
                rows=run_phase(planned,scenarios,owner.environment,_configuration(),concurrency)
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
    if frozen.get('local_measurement')!=manifest.get('local_measurement'):
        raise ValueError('AG06冻结测量策略漂移')
    if frozen.get('projection_relative_mode')!=manifest.get('projection_relative_mode'):
        raise ValueError('AG06冻结相对适用范围漂移')
    if frozen.get('recovery_relative_mode')!=manifest.get('recovery_relative_mode'):
        raise ValueError('AG06冻结恢复受理范围漂移')
    for variant in ("control","candidate"):
        if set(frozen["sources"].get(variant,{}))!={"agent","phone"}:
            raise ValueError("AG06双仓候选缺失")
    validate_control_correction(frozen,manifest)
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
    completed=subprocess.run(["git","-c","core.autocrlf=false","apply","-"],input=patch,cwd=source_root,
        env=environment,capture_output=True)
    if completed.returncode:
        raise ValueError("观测补丁无法应用到固定控制源码")


def frozen_bridge_bytes(repository,revision,relative):
    """读取冻结提交原始桥文件，不受工作区未提交内容或Windows换行转换影响。"""
    if Path(relative).is_absolute() or '..' in Path(relative).parts:
        raise ValueError('测试桥Git路径非法')
    return subprocess.check_output(['git','-C',str(repository),'show',revision+':'+relative])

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
    # Phone仓保留较深的历史截图路径。短绝对前缀避免Windows 260字符限制；完整版本
    # 仍写入归档身份收据，不能为缩短路径而漏导出历史文件或依赖其他工作树junction。
    source_root=Path(os.getenv("AG06_BUILD_ROOT","C:/ag06-build/performance"))/format(time.time_ns(),'x')
    bridge=Path(frozen["repository_roots"]["phone"])/"backend/src/test/java/com/fandazi/feature/agent/AgentTaskOnlineFixtureBridge.java"
    bridge_bytes=frozen_bridge_bytes(Path(frozen['repository_roots']['phone']),frozen['sources']['candidate']['phone'],
        bridge.relative_to(Path(frozen['repository_roots']['phone'])).as_posix())
    variants={};runtime_rules={}
    candidate_agent=Path(frozen["repository_roots"]["agent"])
    telemetry=subprocess.check_output(["git","-C",str(candidate_agent),"show",
        frozen["sources"]["candidate"]["agent"]+":service/telemetry.py"])
    for variant in ("control","candidate"):
        sources=frozen["sources"][variant]
        paths={}
        for repository in ("agent","phone"):
            paths[repository]=export_source(Path(frozen["repository_roots"][repository]),
                sources[repository],source_root/(variant+'-'+repository),
                output.parent/f"{variant}-{repository}-archive.json")
        if variant=="control":
            # 仅加入r1的观测补丁；控制业务、模型参数、检查点和工具顺序保持原提交。
            apply_overlay(paths["agent"],root/manifest["files"]["instrumentation"]["path"])
            (paths["agent"]/"service/telemetry.py").write_bytes(telemetry)
            apply_overlay(paths["phone"],root/manifest["files"]["spring_instrumentation"]["path"])
        else:
            if (paths["agent"]/"service/telemetry.py").read_bytes()!=telemetry:
                raise ValueError("AG06候选观测模块身份漂移")
        # 测试桥双方同源；每轮目录独占以避免旧桥缓存，完整摘要另写入版本收据。
        target=paths["phone"]/bridge.relative_to(Path(frozen["repository_roots"]["phone"]))
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(bridge_bytes)
        base._compile_phone_snapshot(paths["phone"],output.parent/f"{variant}-phone-build.log")
        local=deepcopy(cfg);local.update(root=str(paths["agent"]),phone=str(paths["phone"]),goal_recovery_enabled=True)
        if cfg.get("local_rule_approval_path"):
            runtime_rules[variant]=base._materialize_approved_local_rule(Path(cfg["root"]),paths["agent"],Path(cfg["local_rule_approval_path"]))
        config_path=private/(variant+".json")
        config_path.write_text(json.dumps(local,ensure_ascii=False,indent=2),encoding="utf-8")
        variants[variant]=base.SourceVariant(variant,sources["agent"],sources["phone"],
            paths["agent"],paths["phone"],config_path)
    # 在启动任何服务前保存双方真实路径/插桩/规则身份；私有配置正文不进入安全证据。
    base._atomic_json(output.with_name(output.stem+'-source-variants.json'),{
        'sources':frozen['sources'],'runtime_conditions':frozen.get('runtime_conditions'),
        'runtime_rules':runtime_rules,'telemetry_sha256':hashlib.sha256(telemetry).hexdigest(),
        'bridge_sha256':hashlib.sha256(bridge_bytes).hexdigest(),'observation_patch_sha256':{
            key:manifest['files'][key]['sha256'] for key in ('instrumentation','spring_instrumentation')},
        'variants':{name:{'agent_root':str(value.agent_root),'phone_root':str(value.phone_root)} for name,value in variants.items()}})
    return variants

def run_matrix_cell(cell,variant,scenarios,output,condition,sources):
    """保留一格完整生命周期；失败仍返回已有样本、资源及异常身份，绝不自动重试。

    输入为固定格和归档版本，输出原始格证据；临时观测环境在所有退出路径恢复。
    Spring与Python同时开启同源观测，不能缺失后台阶段后仍宣称归因完整。
    """
    from tests.ag05_evaluation.live_backend import ProductionLiveBackend
    from tests.ag06_performance.trace_artifacts import collect_trace_summary
    label=f'{output.stem}-{cell.variant}-c{cell.concurrency}-b{cell.batch}'
    owner=ProductionLiveBackend(variant.config_path,label,environment_factory=PreparationEnvironment)
    previous={key:os.environ.get(key) for key in ('AG06_TELEMETRY_PATH','AG06_STAGE_METRICS_ENABLED')}
    os.environ['AG06_TELEMETRY_PATH']=str(output.with_name(label+'-trace-{pid}.jsonl'))
    os.environ['AG06_STAGE_METRICS_ENABLED']='true'
    row={'variant':cell.variant,'concurrency':cell.concurrency,'batch':cell.batch,
        'condition_sha256':condition,'source_commits':sources,'processes_alive':False,
        'warmups':[],'samples':[],'resource_observations':[]}
    monitor=None
    try:
        owner.start();monitor=ResourceMonitor(owner.environment);monitor.start()
        row['warmups']=run_phase(cell.warmups,scenarios,owner.environment,variant.config_path,cell.concurrency)
        # 产品HTTP/工具已返回仍可能在最后完成事务失败。预热后先读真实回执，
        # 缺失或未提交立即停止，不能继续付费正式样本，也不能用私有检查点代替。
        row['completion_verification']={'warmups':verify_completed_turns(owner.environment)}
        if row['completion_verification']['warmups']['status']!='passed':
            row['measurement_failure']='turn_completion_invalid'
        if not row.get('measurement_failure') and not any(base._sample_failed(sample) for sample in row['warmups']):
            row['samples']=run_phase(cell.samples,scenarios,owner.environment,variant.config_path,cell.concurrency)
            # 正式阶段结束同样核查所有本格普通认领；计时数据原样保留，失败不重试。
            row['completion_verification']['samples']=verify_completed_turns(owner.environment)
            if row['completion_verification']['samples']['status']!='passed':
                row['measurement_failure']='turn_completion_invalid'
        row['processes_alive']=all(p.process and p.process.poll() is None for p in owner.environment.processes)
    except Exception as error:
        # 异常正文可能包含私密输入，公共检查点只记类型，完整现场仍在私有日志。
        row['interruption']={'type':type(error).__name__}
    finally:
        try:
            if monitor is not None:row['resource_observations']=monitor.stop()
        finally:
            try:owner.close()
            finally:
                for key,value in previous.items():
                    if value is None:os.environ.pop(key,None)
                    else:os.environ[key]=value
                row['telemetry']=collect_trace_summary(output.with_name(label+'.json'),spring_directories=[owner.environment.rt])
                if (row['telemetry']['invalid_records'] or not row['telemetry']['records']
                        or 'spring.complete' not in row['telemetry']['stage_metrics']):
                    row.setdefault('measurement_failure','telemetry_missing_or_invalid')
                base._atomic_json(output.with_name(label+'-cell.json'),row)
    return row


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
        "runtime_conditions":frozen.get('runtime_conditions'),
        "first_content_definition":"第一轮产品HTTP完成；不含权威前置和响应后证据整理",
        "terminal_definition":"全部用户轮次与最终权威回读完成","blocking_memory_minimum_bytes":None,
        "model_call_scope":"原样本分类下界；完整调用与usage由独立原始阶段观测披露"}
    report={"status":"running","controls":controls,"cells":[],"freeze_sha256":condition}
    try:
        for cell in base.build_cells(specification):
            variant=variants[cell.variant]
            row=run_matrix_cell(cell,variant,scenarios,output,condition,frozen['sources'][cell.variant])
            report['cells'].append(row);warmups=row['warmups'];samples=row['samples']
            base._atomic_json(output,report)
            print(json.dumps({"variant":cell.variant,"concurrency":cell.concurrency,"batch":cell.batch,
                "warmups":len(warmups),"samples":len(samples),"errors":sum(base._sample_failed(row) for row in [*warmups,*samples])}),flush=True)
            if (row.get('interruption') or row.get('measurement_failure')
                    or should_stop(report,thresholds) or len(warmups)!=12 or len(samples)!=36):
                report["status"]="interrupted";break
        else:
            report["status"]="observed"
    except Exception as error:
        report["status"]="interrupted";report["interruption"]={"type":type(error).__name__}
    finally:
        report["score"]=evaluate_ag06(report,thresholds)
        if any(row.get('interruption') or row.get('measurement_failure') for row in report['cells']):
            # 观测缺口也是正式失败，不能在另行评分时仅凭业务样本通过而放行。
            report['score']['candidate_passed']=report['score']['passed']=False
            report['score']['status']='failed'
            report['score']['blocking_failures'].append('cell_execution_or_measurement_failed')
        base._atomic_json(output,report)
    return report
