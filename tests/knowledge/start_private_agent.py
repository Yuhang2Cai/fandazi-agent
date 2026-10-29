"""AG08真实Agent前置：只连接任务私有数据库，复用模型配置但不复制共享服务身份。"""

import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess

import psutil
from dotenv import dotenv_values

from tests.knowledge.private_mysql import ROOT, MYSQL_BIN


def start(attempt="r1",source_root=None,goals=False,observe=False,resources=False,clean=False,budget_seconds=None):
    """初始化私有审计表并启动生产入口；已有进程记录或端口时拒绝重复执行。"""
    repository = Path(__file__).resolve().parents[2]
    if source_root:
        repository=Path(source_root).resolve()
        if not repository.is_relative_to(ROOT.resolve()) or not (repository/"service/app.py").is_file():
            raise ValueError("源码必须是本任务内完整服务快照")
    # r29-r33 保留正式历史，r34 承载 FAQ 预准入修复后的新 Agent 候选；每轮都保留独立身份与日志。
    if attempt not in {"r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15", "r16", "r17", "r18", "r19", "r20", "r21", "r22", "r23", "r24","r25","r26","r27","r28","r29","r30","r31","r32","r33","r34"}:
        raise ValueError("未登记的启动轮次")
    identity = ROOT / ("agent-process.json" if attempt == "r1" else "agent-process-" + attempt + ".json")
    if identity.exists():
        raise RuntimeError("已有Agent身份记录，必须先核查自有进程，不能重复启动")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 19391)) == 0:
            raise RuntimeError("19391已有服务，拒绝接管")
    # 只读取模型所需变量。共享文件中的数据库、令牌、历史路径和通用代理不进入新服务。
    model = dotenv_values("D:/project/-Demo-master/.env")
    allowed = ("QWEN_KEY", "QWEN_NAME", "QWEN_URL", "DASHSCOPE_API_KEY", "EMBEDDING_MODEL", "EMBEDDING_KEY", "MODEL_HTTP_PROXY")
    environment = os.environ.copy()
    for key in allowed:
        if model.get(key):
            environment[key] = model[key]
    required = allowed[:6]
    missing = [key for key in required if not environment.get(key)]
    if missing:
        raise RuntimeError("缺少模型配置项：" + ",".join(missing))
    private = json.loads((ROOT / "mysql-private.json").read_text("utf-8"))
    secret = json.loads((ROOT / "service-private.json").read_text("utf-8"))
    environment.update(DB_URL="jdbc:mysql://127.0.0.1:19336/dianping_intent",
                       DB_USERNAME=private["username"], DB_PASSWORD=private["password"],
                       AGENT_INTERNAL_TOKEN=secret["AGENT_INTERNAL_TOKEN"],
                       SPRING_BOOT_BASE_URL="http://127.0.0.1:19380",
                       MEMORY_CHROMA_PATH=str(ROOT / "memory-chroma"),
                       PYTHONUTF8="1", PYTHONPATH=str(repository))
    if goals:
        # 复用已校验原预算与公开质量证据，只指向本任务scope白名单，不开放真实用户历史。
        deployment=ROOT/'goal-deployment-r1'
        proof=json.loads((deployment/'manifest.json').read_text('utf-8'))
        if proof['exit_code']!=0:raise RuntimeError('目标部署前置未通过')
        for name,digest in proof['config_sha256'].items():
            if hashlib.sha256((deployment/name).read_bytes()).hexdigest()!=digest:raise RuntimeError('部署配置漂移')
        environment.update(CONVERSATION_SYNTHETIC_ONLY='1',CONVERSATION_CONTEXT_CONFIG=str(deployment/'context-config.yaml'),
            TASK_LIFECYCLE_CONFIG=str(deployment/'task-config.yaml'),GOAL_RECOVERY_CONFIG=str(deployment/'goal-config.yaml'),
            CONTEXT_SYNTHETIC_SCOPE_FILE=str(deployment/'synthetic-scopes.json'),QWEN_NAME=proof['model'])
    # 使用仓库原始迁移，不以临时手写表伪装正式依赖。密码仅在子进程环境，不进入命令行。
    migration_identity = []
    mysql_environment = dict(os.environ, MYSQL_PWD=private["password"])
    command = [str(MYSQL_BIN / "mysql.exe"), "--protocol=TCP", "-h127.0.0.1", "-P19336",
               "-u" + private["username"], "--default-character-set=utf8mb4"]
    for name in ("001_create_dianping_intent.sql", "002_extend_intent_audit.sql", "003_single_label_audit.sql"):
        source = repository / "database/schema" / name
        if attempt in {"r3","r4","r5","r6","r7","r8","r9","r10","r11","r12","r13","r14","r15","r18","r19","r20","r21","r22","r23","r24","r25","r26","r27","r28","r29","r30","r31","r32","r33","r34"}:
            # 复用同一私有库、同一迁移源码的r2成功结果；不为应用重启重复DDL或覆盖原迁移日志。
            previous=json.loads((ROOT/"agent-schema-result-r2.json").read_text("utf-8"))
            matched=next(item for item in previous if item["name"]==name)
            if matched["exit_code"]!=0 or matched["sha256"]!=hashlib.sha256(source.read_bytes()).hexdigest():
                raise RuntimeError("迁移源码或原结果变化，不能复用")
            migration_identity.append({**matched,"reused_from":"agent-schema-result-r2.json"})
            continue
        result = subprocess.run(command, input=source.read_bytes(), capture_output=True, env=mysql_environment, timeout=30)
        (ROOT / ("agent-schema-" + attempt + "-" + name + ".log")).write_bytes(result.stdout + result.stderr)
        migration_identity.append(dict(name=name, sha256=hashlib.sha256(source.read_bytes()).hexdigest(), exit_code=result.returncode))
        if result.returncode:
            raise RuntimeError("私有审计迁移失败：" + name)
    with (ROOT / ("agent-schema-result-" + attempt + ".json")).open("x", encoding="utf-8") as result_file:
        json.dump(migration_identity, result_file, indent=2)
    executable = ROOT / ("clean-python-r1/Scripts/python.exe" if clean else "python-env/Scripts/python.exe")
    if clean:
        # 新环境必须安装成功并通过pip一致性检查；禁止退回继承全局包的旧解释器掩盖缺依赖。
        install=json.loads((ROOT/'clean-python-r1-install-r2-exit.json').read_text('utf-8-sig'))
        check=json.loads((ROOT/'clean-python-r1-check.json').read_text('utf-8'))
        if install['exit_code']!=0 or check['exit_code']!=0:raise RuntimeError('干净依赖前置未通过')
    arguments = [str(executable), "-m", "uvicorn", "service.app:create_app", "--factory", "--host", "127.0.0.1", "--port", "19391"]
    if resources and observe:raise ValueError('不同观察装配必须分轮运行')
    if resources:
        # 只读观察器固定副本与摘要，不修改候选产品文件；没有模型/工具替身。
        observer=ROOT/('resource-observer-'+attempt);observer.mkdir(exist_ok=False)
        source=Path(__file__).with_name('resource_observed_app.py')
        destination=observer/'ag08_resource_app.py';destination.write_bytes(source.read_bytes())
        (observer/'manifest.json').write_text(json.dumps(dict(observer_sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
            product_source=str(repository),role='真实生产依赖，只读资源观察；非正式性能'),ensure_ascii=False,indent=2),'utf-8')
        arguments[3]='ag08_resource_app:create_observed_app'
        environment['PYTHONPATH']=os.pathsep.join([str(repository),str(observer)])
    if observe:
        # 观察代码单独冻结，服务及模型仍来自同一隔离候选；仅保留合成Planner响应，不修改其返回或异常。
        observer=ROOT/'goal-observer-r1';proof=json.loads((observer/'manifest.json').read_text('utf-8'))
        fresh=json.loads((observer/'migration-fresh-readback.json').read_text('utf-8'))
        if not goals or not fresh['context_column_present'] or hashlib.sha256((observer/'ag08_observed_app.py').read_bytes()).hexdigest()!=proof['observer_sha256']:
            raise RuntimeError('观察装配前置或源码不符')
        arguments[3]='ag08_observed_app:create_observed_app'
        # 每个新诊断实例单独保存响应，不能覆盖原r7首败或把两次随机模型输出拼成一次。
        response_dir='responses' if attempt=='r7' else 'responses-'+attempt
        environment.update(PYTHONPATH=os.pathsep.join([str(repository),str(observer)]),AG08_GOAL_OBSERVATION_DIR=str(observer/response_dir))
    # 与Spring部署参数使用同一个预先选择的总预算，可信JWT只允许进一步缩短。
    if budget_seconds is not None:
        if type(budget_seconds) is not int or not 0<budget_seconds<=120:raise ValueError('非法请求预算')
        environment['AG08_REQUEST_BUDGET_SECONDS']=str(budget_seconds)
    # 无可见窗口启动后台服务，输出只落本任务目录；后续退出必须核对创建时间及命令身份。
    with (ROOT / ("agent-start-" + attempt + ".log")).open("xb") as log:
        process = subprocess.Popen(arguments, cwd=repository, env=environment, stdout=log, stderr=log,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
    record = dict(pid=process.pid, create_time=psutil.Process(process.pid).create_time(),
                  command=arguments, cwd=str(repository), port=19391,
                  goal_deployment=goals,
                  planner_observation=observe,
                  resource_observation=resources,
                  clean_environment=clean,
                  request_budget_seconds=budget_seconds if budget_seconds is not None else 120,
                  configuration_presence={key: bool(environment.get(key)) for key in allowed})
    identity.write_text(json.dumps(record, indent=2), "utf-8")
    print(json.dumps(dict(pid=process.pid, port=19391, schema_count=len(migration_identity))))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="启动显式编号的私有Agent，保留每轮首次失败")
    parser.add_argument("--attempt", default="r1")
    parser.add_argument("--source-root")
    parser.add_argument('--goals',action='store_true')
    parser.add_argument('--observe',action='store_true')
    parser.add_argument('--resources',action='store_true')
    parser.add_argument('--clean',action='store_true')
    parser.add_argument('--budget-seconds',type=int)
    args=parser.parse_args()
    start(args.attempt,args.source_root,args.goals,args.observe,args.resources,args.clean,args.budget_seconds)
