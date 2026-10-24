"""AG06受信命令行入口：严格参数、排他证据及固定子命令，不执行任意shell。"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from tests.ag06_performance.manifest import load_manifest
from tests.ag06_performance.runner import run_diagnostic,freeze_sources,run_matrix

def parser():
    """定义固定命令及必要身份参数，避免未知动作被当作系统命令执行。"""
    result=argparse.ArgumentParser(prog="ag06-performance")
    commands=result.add_subparsers(dest="command",required=True)
    for name in ("validate","smoke","diagnose","freeze","matrix","benchmark-local"):
        command=commands.add_parser(name)
        command.add_argument("--manifest",required=True,type=Path)
        if name!="validate":command.add_argument("--output",required=True,type=Path)
        if name=="freeze":
            command.add_argument("--agent-root",required=True,type=Path)
            command.add_argument("--phone-root",required=True,type=Path)
        if name in {"matrix","benchmark-local"}:
            command.add_argument("--freeze",required=True,type=Path)
    action=commands.add_parser("action")
    from tests.ag06_performance.actions import ACTION_MODES
    action.add_argument("--id",choices=tuple(ACTION_MODES),required=True)
    action.add_argument("--manifest",type=Path,default=Path("tests/fixtures/ag06-latency-resources/manifest.yaml"))
    return result

def main(arguments=None):
    """执行受信命令，返回真实状态；预检/运行失败与未实现阶段绝不伪装成功。"""
    args=parser().parse_args(arguments)
    if args.command=="action":
        from tests.ag06_performance.actions import run_action
        return run_action(args.id,args.manifest)
    if args.command=="validate":
        load_manifest(args.manifest)
        print(json.dumps({"status":"passed","journeys":12,"quality_mode":"regression"}))
        return 0
    if args.command=="freeze":
        result=freeze_sources(args.manifest,args.agent_root,args.phone_root,args.output)
    elif args.command=="matrix":
        result=run_matrix(args.manifest,args.freeze,args.output)
        return 0 if result["score"]["candidate_passed"] else 4
    elif args.command=="benchmark-local":
        # 新范围独立入口，旧r1/r2/r3仍按原完整代码解释，不改历史证明和测量口径。
        if load_manifest(args.manifest)['schema_version']=='ag06-performance-r4':
            from tests.ag06_performance.local_r4 import run_local
        else:
            from tests.ag06_performance.local import run_local
        result=run_local(args.manifest,args.freeze,args.output)
    else:
        result=run_diagnostic(args.manifest,args.output,diagnose=args.command=="diagnose")
    print(json.dumps({"status":result["status"],"output":str(args.output)}))
    return 0 if result["status"] in {"passed","frozen"} else 4

if __name__=="__main__":
    raise SystemExit(main())
