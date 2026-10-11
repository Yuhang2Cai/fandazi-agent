"""CC10并发取消归因：同样的真实HTTP/SSE，分开观察连接获取、SQL及提交等待。

每方案冷启动后预热10、并发20采样100；装饰诊断不能代替无装饰三档三批验收。
只操作显式生命周期脚本拥有的本任务服务，报告不保存认证令牌、SQL正文或参数。
"""
import argparse,asyncio,json,os,subprocess,sys
from pathlib import Path
import httpx
from tests.run_context_control_performance import databases,prepare,VARIANTS,counts,measure,quantile


ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'.runtime/context-coreference'


async def run(args):
    """先准备实际停点，再逐方案冷启动测量；真实业务或首内容失败立即保留证据并停止。"""
    assert args.version.startswith('r') and args.version[1:].isdigit()
    output=RUNTIME/('cc10-concurrent-profile-'+args.version+'.json')
    assert not output.exists(),'诊断必须使用新版本，不覆盖历史结果'
    agent,business=databases();prepared={};reports={}
    def lifecycle(action,name):
        """计量器与可选连接池参数对两方案一致；未知PID由原生命周期守卫拒绝操作。"""
        environment={**os.environ,'CC10_PROFILE':'1','CC10_PROFILE_OUTPUT':str(RUNTIME/('cc10-concurrent-profile-'+args.version+'-'+name+'.jsonl'))}
        if args.pool_size:environment['CC10_PROFILE_POOL_SIZE']=str(args.pool_size)
        subprocess.run([sys.executable,args.lifecycle_script,action,name],env=environment,check=True)
    def save():
        """每组实际完成即保存；中途失败不能使已测分母消失。"""
        output.write_text(json.dumps(dict(version=args.version,concurrency=20,warmup=10,samples=100,
            pool_size=args.pool_size or 'default-5-overflow10',reports=reports),ensure_ascii=False,indent=2),encoding='utf-8')
    try:
        for name in ('b2','full'):
            path=RUNTIME/('cc10-concurrent-profile-'+args.version+'-'+name+'.jsonl')
            assert not path.exists(),'不得混入其他诊断的逐轮计量'
            lifecycle('start',name)
            try:prepared[name]=prepare(name,110,agent,business)
            finally:lifecycle('stop',name)
        async with httpx.AsyncClient(trust_env=False,timeout=60,limits=httpx.Limits(max_connections=100,max_keepalive_connections=100)) as client:
            for name in ('b2','full'):
                lifecycle('start',name)
                data=prepared[name];before=counts(business,data['owner']);semaphore=asyncio.Semaphore(20)
                async def one(fixture):
                    """复用原真实SSE/HTTP计量，队列等待在开始计时前完成。"""
                    async with semaphore:return await measure(client,'http://127.0.0.1:'+str(VARIANTS[name][0]),data['token'],fixture)
                warm=await asyncio.gather(*(one(row) for row in data['fixtures'][:10]))
                reports[name]=dict(warmup_rows=warm);save()
                assert all(row['error'] is None for row in warm),'诊断预热失败'
                rows=await asyncio.gather(*(one(row) for row in data['fixtures'][10:]))
                reports[name]['rows']=rows;save()
                actual_runs={row['run'] for row in data['fixtures'][10:]}
                records=[json.loads(line) for line in (RUNTIME/('cc10-concurrent-profile-'+args.version+'-'+name+'.jsonl')).read_text(encoding='utf-8').splitlines()]
                records=[row for row in records if row['run'] in actual_runs]
                operations={kind:[sum(op['elapsed_ms'] for op in row['operations'] if op['kind']==kind) for row in records]
                    for kind in ('CONNECT','COMMIT','SELECT','INSERT','UPDATE','DELETE')}
                reports[name]=dict(rows=rows,records=records,business_before=before,business_after=counts(business,data['owner']),
                    http_p50=quantile([row['elapsed_ms'] for row in rows],.5),http_p95=quantile([row['elapsed_ms'] for row in rows],.95),
                    engine_p50=quantile([row['engine_ms'] for row in records],.5),engine_p95=quantile([row['engine_ms'] for row in records],.95),
                    operation_ms={kind:dict(p50=quantile(values,.5),p95=quantile(values,.95),total=sum(values)) for kind,values in operations.items()})
                save()
                print(json.dumps({name:{key:value for key,value in reports[name].items() if key not in {'rows','records'}}},ensure_ascii=False),flush=True)
                assert len(records)==100 and all(row['error'] is None and row['first_content_ms'] is not None for row in rows)
                assert before==reports[name]['business_after'],'诊断负载产生业务或工具增量'
                lifecycle('stop',name)
    finally:
        for name in ('b2','full'):lifecycle('stop',name)
        agent.dispose();business.dispose()


if __name__=='__main__':
    # 默认条件复现R5资源配置；连接池消融需显式传参并记录，不能静默修改正式验收环境。
    parser=argparse.ArgumentParser();parser.add_argument('--version',required=True);parser.add_argument('--lifecycle-script',required=True)
    parser.add_argument('--pool-size',type=int)
    asyncio.run(run(parser.parse_args()))
