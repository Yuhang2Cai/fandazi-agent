"""AG07只读运维CLI：消费安全事件与本机状态，不触发模型、业务或远端通知。

根目录须预先声明并设置私有ACL；events保存各实例事件，deployment.json固定版本。
游标、窗口事实、告警一起原子提交。watch只单轮持锁，间隔允许人工确认。
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import sys
import time

from operations.aggregate import aggregate
from operations.alerts import AlertEngine
from operations.local_files import atomic_json,read_json,state_lock,verify_private
from operations.reader import read_incremental,_safe_path
from operations.pricing import utc_stamp


def _stamp(value):
    """统一UTC窗口，仅用于本机观测，不据此推导跨进程精确耗时。"""
    return datetime.fromtimestamp(value,timezone.utc).isoformat()


def load_state(root):
    """只读本根固定状态文件；损坏不重置，避免重复消费与丢失未闭合告警。"""
    path=Path(root)/'monitor.json';_safe_path(path)
    if not path.exists():return {'version':'ag07.monitor.v1','reader':None,'records':[],'engine':None,'as_of':None}
    result=read_json(path)
    if result.get('version')!='ag07.monitor.v1' or not isinstance(result.get('records'),list):
        raise ValueError('invalid_monitor_state')
    return result


def _health(root,now):
    """读取最多16个实例固定状态，缺失明确unknown；不扫描数据库或业务目录。"""
    base=Path(root)/'events';folders=[base]
    for index,path in enumerate(base.iterdir()):
        if index>=128:raise ValueError('health_directory_budget')
        if re.fullmatch(r'[0-9a-f]{32}|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}',path.name):
            _safe_path(path)
            if path.is_dir():folders.append(path)
    if len(folders)>16:raise ValueError('health_instance_budget')
    rows=[]
    for folder in folders:
        path=folder/'status.json';_safe_path(path)
        if path.exists():rows.append(read_json(path,16384))
    if not rows:return {}
    def epoch(value):
        """状态缺时间保留未知，坏时间使本轮监控明确失败。"""
        return utc_stamp(value).timestamp() if value is not None else None
    result={}
    for key in ('heartbeat','last_flush'):
        values=[epoch(row.get(key)) for row in rows]
        result[key]=min(values) if all(x is not None for x in values) else None
    for key in ('dropped','sink_error'):
        values=[row.get(key) for row in rows]
        if any(type(x) is not int or x<0 for x in values):raise ValueError('invalid_health_counter')
        result[key]=sum(values)
    return result


def poll(root,now=None):
    """执行一轮增量采集并持久化；未归档的任何失败不得推进游标。"""
    root=Path(root);verify_private(root);now=time.time() if now is None else now
    with state_lock(root):
        state=load_state(root);deployment=read_json(root/'deployment.json',4096)
        start=_stamp(now-60);end=_stamp(now)
        batch=read_incremental(root/'events',state['reader'],start)
        records=[row for row in state['records'] if utc_stamp(row['utcTime']).timestamp()>=now-60]+batch['records']
        if any(row['releaseId'] not in (deployment['release'],None) for row in records):raise ValueError('monitor_release_mismatch')
        summary=aggregate(records,start,end)
        active=[row for row in records if utc_stamp(row['utcTime']).timestamp()<now]
        # 未终态请求独立保留，不能被窗口淘汰误当完成；状态上限满时明确失败而不丢请求。
        pending=state.get('pending_requests',{})
        for row in sorted(batch['records'],key=lambda row:row['utcTime']):
            if row['eventType']!='request' or not row['requestKey']:continue
            if row['status']=='accepted':pending.setdefault(row['requestKey'],utc_stamp(row['utcTime']).timestamp())
            elif row['status'] in ('ok','error','cancelled'):pending.pop(row['requestKey'],None)
        if len(pending)>256:raise ValueError('pending_request_budget')
        slow=sum(now-started>30 for started in pending.values())
        # 连续依赖错误仅看实际相关结果顺序；无结果时保留未知，不能当健康成功。
        relevant=sorted((row for row in active if row['eventType'] in ('request','tool') and row['status'] in ('ok','error','committed','denied')),key=lambda row:row['utcTime'])
        streak=None if not relevant else 0
        for row in relevant:
            streak=streak+1 if row['errorCode'] in ('DEPENDENCY_UNAVAILABLE','TIMEOUT') else 0
        snapshot={'release':deployment['release'],'window_id':int(now//60),'completed':summary['requests']['completed'],
            'errors':summary['requests']['error'],'dependency_errors':streak,'rejected':summary['requests']['rejected'],
            # 触发只消费新增事件，未闭合由状态机锁存；已核查的旧事件不能每轮重新打开。
            'unknown_writes':list({row['executionKeyHash'] or row['runKey'] or '0'*24 for row in batch['records'] if row['eventType']=='tool' and row['status']=='unknown'}),
            'conflicts':list({row['executionKeyHash'] or row['runKey'] or '0'*24 for row in batch['records'] if row['errorCode']=='STATE_CONFLICT'}),
            'cleared_writes':[], 'unknown_usage':summary['models']['unknown_usage_calls'],'slow_requests':slow,
            'lag':batch['lag'],**_health(root,now)}
        # 受信本机补充来源由权威只读采集器写入，缺省不编造控制/资源/原键核查事实。
        supplement=root/'health.json';_safe_path(supplement)
        if supplement.exists():
            extra=read_json(supplement,16384)
            if 0<=now-utc_stamp(extra['utc']).timestamp()<=30 and extra.get('release')==deployment['release']:
                for key in ('control_age','outbox_enabled','outbox_age','ended_resource_age','budget_ratio'):
                    if key in extra:snapshot[key]=extra[key]
                # 仅接受受信只读采集器的同键权威回执摘要和行数；普通clear声明无效。
                reconciled=extra.get('authoritative_reconciliations',[])
                if not isinstance(reconciled,list) or len(reconciled)>256:raise ValueError('reconciliation_budget')
                for receipt in reconciled:
                    if (not isinstance(receipt,dict) or receipt.get('source')!='spring_receipt'
                            or not re.fullmatch('[0-9a-f]{24}',str(receipt.get('execution_key_hash','')))
                            or not re.fullmatch('[0-9a-f]{64}',str(receipt.get('evidence_sha256','')))
                            or (receipt.get('state'),receipt.get('row_count')) not in [('committed',1),('rejected',0)]):
                        raise ValueError('invalid_authoritative_reconciliation')
                    snapshot['cleared_writes'].append(receipt['execution_key_hash'])
        engine=AlertEngine(state['engine']);notifications=engine.evaluate(snapshot,now)
        result={'as_of':now,'metrics':summary,'alerts':list(engine.state['alerts'].values()),'notifications':notifications,
            'coverage':{'control':'observed' if 'control_age' in snapshot else 'unknown',
                'resource':'observed' if 'ended_resource_age' in snapshot else 'unknown',
                'cost':'observed' if snapshot.get('budget_ratio') is not None else 'unknown',
                'remote_notification':'not_configured'},
            'read':{'new_events':len(batch['records']),'bytes':batch['bytes_read'],'lag':batch['lag']}}
        state.update(reader=batch['state'],records=records,engine=engine.state,as_of=now,summary=result,pending_requests=pending)
        atomic_json(root/'monitor.json',state)
        return result


def metrics(root,window=60,now=None):
    """只展示实际保留的最近1—60秒；不读取无限历史或捏造较长窗口。"""
    if type(window) is not int or not 1<=window<=60:raise ValueError('unsupported_metrics_window')
    state=load_state(root);now=time.time() if now is None else now
    return aggregate(state['records'],_stamp(now-window),_stamp(now))


def main(argv=None):
    """安全本机命令入口，错误仅固定类别；返回0或2，不把stderr故障冒称健康。"""
    parser=argparse.ArgumentParser();parser.add_argument('--root')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('status');trace=sub.add_parser('trace');trace.add_argument('--key',required=True)
    met=sub.add_parser('metrics');met.add_argument('--window',type=int,default=60)
    alerts=sub.add_parser('alerts');a=alerts.add_subparsers(dest='action',required=True);a.add_parser('list')
    ack=a.add_parser('ack');ack.add_argument('--id',required=True);ack.add_argument('--reason-code',required=True)
    watch=sub.add_parser('watch');watch.add_argument('--max-polls',type=int,required=True)
    # 冻结计划示例把--root放在子命令后；兼容前后两种位置，不更改用户执行契约。
    for command in (sub.choices['status'],trace,met,alerts,a.choices['list'],ack,watch):
        command.add_argument('--root',default=argparse.SUPPRESS)
    args=parser.parse_args(argv)
    try:
        if not args.root:raise ValueError('private_root_required')
        root=Path(args.root);verify_private(root)
        if args.command=='watch':
            if not 1<=args.max_polls<=6:raise ValueError('watch_poll_budget')
            for count in range(args.max_polls):
                print(json.dumps(poll(root),ensure_ascii=True),flush=True)
                if count+1<args.max_polls:time.sleep(10)
            return 0
        state=load_state(root)
        if args.command=='status':result=state.get('summary',{'status':'no_data'})
        elif args.command=='metrics':result=metrics(root,args.window)
        elif args.command=='trace':
            if not re.fullmatch('[0-9a-f]{24}',args.key):raise ValueError('invalid_trace_key')
            result=[row for row in state['records'] if args.key in [row.get(key) for key in ('requestKey','runKey','taskKey','traceKey','executionKeyHash')]]
        elif args.action=='list':result=list(AlertEngine(state['engine']).state['alerts'].values())
        else:
            with state_lock(root):
                state=load_state(root);engine=AlertEngine(state['engine']);result=engine.ack(args.id,args.reason_code)
                state['engine']=engine.state
                if 'summary' in state:state['summary']['alerts']=list(engine.state['alerts'].values())
                atomic_json(root/'monitor.json',state)
        print(json.dumps(result,ensure_ascii=True));return 0
    except Exception as error:
        # 任意第三方错误文本可能含路径/凭据，只输出已知安全类别与监控不可用事实。
        reason=str(error) if isinstance(error,ValueError) and re.fullmatch('[a-z_]{1,64}',str(error)) else 'local_monitor_error'
        print(json.dumps({'status':'monitor_degraded','reason':reason}),file=sys.stderr);return 2


if __name__=='__main__':raise SystemExit(main())
