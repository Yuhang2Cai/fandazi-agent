"""TL-09在线运行器：真实生产服务观测与冻结金标分离，全部完成后才发布固定分母评分。

默认执行120首次留出，必须提供预先冻结文件且只能首次启动；开发60显式选development。
凭证从AG03_TASK_ONLINE_CONFIG读取，输出仅含合成关联键/摘要/计数，不含JWT或grant。
"""
from pathlib import Path
import argparse,hashlib,json,os,sys,time

# 支持计划约定的直接脚本调用；项目根仅用于导入，不扫描用户其他文件。
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from tests.task_online_support import OnlineTaskEnvironment
from tests.task_online_metrics import score_records


def holdout_execution_role(*,split,role,has_freeze):
    """校验留出执行角色并返回是否需要创建首次消费锁。

    ``first_use`` 保持原有冻结与一次性消费语义；``diagnostic_replay`` 只允许已经
    消费过的留出集做当前候选回归，结果会携带角色且不能计作首次盲测。
    """
    if split=='development':
        if role!='first_use':raise ValueError('开发分区不支持 diagnostic_replay')
        return False
    if role=='first_use':
        if not has_freeze:raise ValueError('首次留出必须先冻结源码/模型/数据')
        return True
    if role=='diagnostic_replay':return False
    raise ValueError('未知留出执行角色')


def load_split(manifest_path,split):
    """校验固定分区/文件名/字节摘要；缺留出或数据改写在任何模型调用前失败。"""
    manifest_path=Path(manifest_path);manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('spec_version')!='ag03-task-lifecycle-r2' or manifest.get('synthetic_only') is not True:raise ValueError('数据规格或合成范围无效')
    entry=manifest.get(split)
    if not entry or entry.get('file')!=split+'.json':raise ValueError('指定分区尚未冻结')
    path=manifest_path.parent/entry['file']
    if hashlib.sha256(path.read_bytes()).hexdigest()!=entry['sha256']:raise ValueError('数据摘要已变化')
    document=json.loads(path.read_text(encoding='utf-8'));cases=document['cases']
    required=60 if split=='development' else 120
    if document.get('synthetic_only') is not True or len(cases)!=required or entry['count']!=required:raise ValueError('冻结规模不符')
    return manifest,cases


def main():
    """解析参数→核冻结/首次锁→启动真实服务→逐样本观测→完整评分；失败保留已有原始证据。"""
    parser=argparse.ArgumentParser(description='AG03真实生产模型/两库在线验收')
    parser.add_argument('--manifest',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--split',choices=['development','holdout'],default='holdout');parser.add_argument('--freeze',type=Path)
    parser.add_argument('--holdout-role',choices=['first_use','diagnostic_replay'],default='first_use')
    args=parser.parse_args();manifest,cases=load_split(args.manifest,args.split)
    config=os.environ.get('AG03_TASK_ONLINE_CONFIG')
    if not config:raise ValueError('缺少真实服务私有配置，不允许skip或替身')
    from tests.freeze_task_lifecycle_online import configuration_snapshot,calibration_identity
    calibration=calibration_identity(configuration_snapshot(config))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    if args.output.exists():raise FileExistsError('禁止覆盖首次结果')
    needs_lock=holdout_execution_role(split=args.split,role=args.holdout_role,has_freeze=args.freeze is not None)
    if needs_lock:
        from tests.freeze_task_lifecycle_online import verify_freeze
        verify_freeze(args.freeze,args.manifest,config)
        # 首次锁早于任何服务/模型请求，即使网络失败也不能把同一留出重跑称为首次。
        lock=args.freeze.with_suffix('.consumed.json')
        with lock.open('x',encoding='utf-8') as stream:json.dump(dict(started_at=time.time(),output=str(args.output)),stream)
    environment=OnlineTaskEnvironment(config,args.output.stem);observations=[];started=time.monotonic();failure=None
    raw=args.output.with_suffix('.jsonl')
    try:
        environment.start()
        with raw.open('x',encoding='utf-8') as stream:
            for case in cases:
                observed=environment.observe({key:case[key] for key in ['id','query','setup']})
                observations.append(observed);stream.write(json.dumps(observed,ensure_ascii=False)+'\n');stream.flush()
                if len(observations)%10==0:print(json.dumps(dict(completed=len(observations),total=len(cases))),flush=True)
    except Exception as error:
        failure=type(error).__name__
        raise
    finally:
        environment.close()
        # 部分失败仅写incomplete，不对成功子集发布最终覆盖率/准确率。
        result=dict(version=manifest['version'],split=args.split,heldout_role=args.holdout_role,completed=len(observations),total=len(cases),
            data_sha256=manifest[args.split]['sha256'],calibration_identity=calibration,
            elapsed_seconds=time.monotonic()-started,incomplete=failure is not None,error_type=failure,observations=observations)
        if failure is None:result['metrics']=score_records(cases,observations,split=args.split)
        args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(completed=len(observations),metrics=result['metrics']),ensure_ascii=False))
    return 0 if result['metrics']['passed'] else 2


if __name__=='__main__':raise SystemExit(main())
