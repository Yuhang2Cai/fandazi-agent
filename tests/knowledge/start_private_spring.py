"""启动AG08隔离Spring供真实HTTP前置，只读取本任务随机凭据，不修改共享配置。"""

import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import time
import psutil

from tests.knowledge.private_mysql import ROOT


def start(attempt="r1",jar_path=None,goals=False,budget_seconds=None):
    """在空闲19380启动本分支精确JAR，凭据只通过子进程环境传入；保留身份供后续只清理自有进程。"""
    jar = Path("D:/project/phone-agent/.worktrees/codex/ag08-knowledge-qa/backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar")
    if jar_path:
        jar=Path(jar_path).resolve()
        if not jar.is_relative_to(ROOT.resolve()) or not jar.is_file():
            raise ValueError("候选JAR必须来自本任务证据目录")
    java = Path("C:/Users/caid0/.jdks/ms-17.0.17/bin/java.exe")
    # r19-r23 保留正式历史，r24 为 Agent 修复后的全新配对身份；各轮均禁止覆盖旧身份或日志。
    if attempt not in {"r1","r2","r3","r4","r5","r6","r7","r8","r9","r10","r11","r12","r13","r14","r15","r16","r17","r18","r19","r20","r21","r22","r23","r24"}:
        raise ValueError("启动轮次未登记")
    identity_file = ROOT / ("spring-process.json" if attempt=="r1" else "spring-process-"+attempt+".json")
    if identity_file.exists():
        raise RuntimeError("已有本任务Spring身份记录，禁止重复启动")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 19380)) == 0:
            raise RuntimeError("19380已有服务，拒绝接管")
    private = json.loads((ROOT / "mysql-private.json").read_text(encoding="utf-8"))
    environment = os.environ.copy()
    # 仅本任务数据库与内部Agent地址；本轮先验证既有入口，新生命周期另作显式验收。
    environment.update({"DB_URL": "jdbc:mysql://127.0.0.1:19336/fandazi_ai?useUnicode=true&characterEncoding=utf8&serverTimezone=Asia/Shanghai&allowPublicKeyRetrieval=true&useSSL=false", "DB_USERNAME": private["username"], "DB_PASSWORD": private["password"], "JWT_SECRET": secrets.token_hex(32), "AGENT_INTERNAL_TOKEN": secrets.token_hex(32), "AGENT_SERVICE_URL": "http://127.0.0.1:19391", "AGENT_TASK_LIFECYCLE_ENABLED": "false", "AGENT_GOAL_RECOVERY_ENABLED": "false", "SEED_ENABLED": "true"})
    # 内部令牌供后续同任务Agent使用，只存忽略目录，不进入日志/提交。
    if attempt=="r1":
        (ROOT / "service-private.json").write_text(json.dumps({key: environment[key] for key in ("JWT_SECRET", "AGENT_INTERNAL_TOKEN")}), encoding="utf-8")
    else:
        # 重启沿用原合成账号JWT与服务令牌，避免把凭据变化混入功能对照；不输出任何值。
        environment.update(json.loads((ROOT/"service-private.json").read_text("utf-8")))
    if goals:
        # 仅本任务合成目标验收开启；正式默认配置及历史V1轮次不改，协议协商两端必须同时显式声明。
        proof=json.loads((ROOT/'goal-deployment-r1/manifest.json').read_text('utf-8'))
        if proof['exit_code']!=0:raise RuntimeError('目标部署前置未通过')
        environment.update(AGENT_TASK_LIFECYCLE_ENABLED='true',AGENT_TASK_RECONCILE_ENABLED='true',
            AGENT_GOAL_RECOVERY_ENABLED='true',AGENT_SERVICE_GOAL_RECOVERY_ENABLED='true')
    # 预算由验收部署显式固定；参数只缩短服务器配置，不允许公开客户端改变。
    if budget_seconds is not None:
        if type(budget_seconds) is not int or not 0<budget_seconds<=120:raise ValueError('非法请求预算')
        environment['AGENT_REQUEST_BUDGET_MILLIS']=str(budget_seconds*1000)
    with (ROOT / ("spring-start.log" if attempt=="r1" else "spring-start-"+attempt+".log")).open("xb") as output:
        process = subprocess.Popen([str(java), "-Dfile.encoding=UTF-8", "-Xms128m", "-Xmx512m", "-jar", str(jar), "--server.port=19380", "--server.address=127.0.0.1"], env=environment, cwd=jar.parents[1], stdout=output, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    identity = {"pid": process.pid, "createdAt": psutil.Process(process.pid).create_time(), "executable": str(java), "jar": str(jar), "jarSha256": hashlib.sha256(jar.read_bytes()).hexdigest(), "port": 19380,"goal_deployment":goals}
    identity['request_budget_seconds']=budget_seconds if budget_seconds is not None else 120
    identity_file.write_text(json.dumps(identity, indent=2), encoding="utf-8")
    print(json.dumps({"started": True, "pid": process.pid, "port": 19380}))


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser(description="显式轮次启动私有Spring，旧证据不覆盖")
    parser.add_argument("--attempt",default="r1")
    parser.add_argument("--jar")
    parser.add_argument('--goals',action='store_true')
    parser.add_argument('--budget-seconds',type=int)
    args=parser.parse_args()
    start(args.attempt,args.jar,args.goals,args.budget_seconds)
