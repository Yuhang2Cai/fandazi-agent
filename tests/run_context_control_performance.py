"""CC-10真实控制路径性能：B2、近三轮、完整方案使用相同无授权购买停点再取消。

公开HTTP和SSE均由真实Spring/Agent处理，只有测量前克隆合成等待点以避免990次
无关在线模型预置。clone不携带prepared/grant/写入，数据库限定本任务13316。
固定每档10预热、100样本、三批；三方案按三阶轮换平衡冷启动位置。首内容无观测
保持None，不能用HTTP完成补造。
"""
import argparse,asyncio,copy,hashlib,json,os,subprocess,sys,time,uuid
from pathlib import Path
from datetime import datetime,timezone
import httpx
from dotenv import dotenv_values
from sqlalchemy import create_engine,text,URL,MetaData,Table,select,insert
from urllib.parse import urlsplit
from service.providers import service_database_url
from service.state import MySqlRunStore
from conversation.models import ConversationScope,ConversationEvent,canonical
from conversation.store import ConversationStore
from evaluation.gateway import is_effective_content

ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'.runtime/context-coreference'
VARIANTS={'b2':(8084,8094,'2.0'),'recent':(8085,8095,'2.1'),'full':(8083,8093,'2.1')}


def quantile(values,fraction):
    """固定最近秩分位，不剔除慢请求；空分母保持None。"""
    import math
    ordered=sorted(values)
    return ordered[max(0,math.ceil(len(ordered)*fraction)-1)] if ordered else None


def balanced_variant_order(variants,batch):
    """按批次循环左移方案，使三批内每个方案恰好各占一次首位、中位和末位。

    参数 ``variants`` 是冻结方案顺序，``batch`` 是从零开始的批次号；返回独立列表，调用方
    后续修改不会污染原配置。方案重复会破坏位置平衡并伪造成对比较，因此在启动服务前拒绝。
    """
    ordered=list(variants)
    if not ordered or len(set(ordered))!=len(ordered):raise ValueError('性能方案为空或存在重复，不能生成平衡顺序')
    if isinstance(batch,bool) or not isinstance(batch,int) or batch<0:raise ValueError('性能批次号必须是非负整数')
    offset=batch%len(ordered)
    return ordered[offset:]+ordered[:offset]


def databases():
    """只允许本任务本地双库；读取忽略目录私有配置，不把连接串输出到结果。"""
    native=dotenv_values(os.environ['CONTEXT_TEST_MYSQL_ENV']);private=dotenv_values(os.environ['CONTEXT_LIVE_PRIVATE_ENV'])
    business=urlsplit(private['DB_URL'].removeprefix('jdbc:'))
    engines=(create_engine(service_database_url(native['DB_URL'],native['DB_USERNAME'],native['DB_PASSWORD'])),
        create_engine(URL.create('mysql+pymysql',username=private['DB_USERNAME'],password=private['DB_PASSWORD'],
            host=business.hostname,port=business.port,database=business.path.lstrip('/'),query={'charset':'utf8mb4'})))
    assert all(engine.url.host=='127.0.0.1' and engine.url.port==13316 for engine in engines)
    assert [engine.url.database for engine in engines]==['dianping_intent','fandazi_context_cc10']
    return engines


def mysql_runtime_controls(engine):
    """从专用 MySQL 读取实际全局控制条件，禁止在结果中把预期值硬编码成实测值。"""
    with engine.connect() as connection:
        maximum=int(connection.execute(text("SELECT @@GLOBAL.max_connections")).scalar_one())
        flush=int(connection.execute(text("SELECT @@GLOBAL.innodb_flush_log_at_trx_commit")).scalar_one())
        binary_log=int(connection.execute(text("SELECT @@GLOBAL.sync_binlog")).scalar_one())
    return dict(mysql_max_connections=maximum,
        mysql_durability=dict(innodb_flush_log_at_trx_commit=flush,sync_binlog=binary_log))


def prepare(variant,count,agent,business):
    """先实际走一轮购买追问再复制无授权停点；每份新的run/session/epoch归属同一合成账户。

    性能样本只计取消，不把人工预置或第一次在线模型耗时混入；这种固定停点负载
    不代表长历史、多工具或模型路径，其他场景在真实链路及在线对照中单独验收。
    """
    sport,aport,protocol=VARIANTS[variant];base='http://127.0.0.1:'+str(sport)
    with httpx.Client(trust_env=False,timeout=150) as client:
        health=client.get('http://127.0.0.1:'+str(aport)+'/internal/v2/health');assert health.status_code==200
        registration=client.post(base+'/api/auth/register',json=dict(username='cc10_perf_'+uuid.uuid4().hex[:16],password=uuid.uuid4().hex))
        assert registration.status_code==201
        auth=registration.json();owner=str(auth['user']['id']);token=auth['token'];headers={'Authorization':'Bearer '+token};seed=str(uuid.uuid4())
        result=client.post(base+'/api/agent/sessions/'+seed+'/messages',headers=headers,
            json=dict(text='购买套餐',mode='CONFIRM',clientMessageKey=uuid.uuid4().hex));assert result.status_code==200
        assert result.json()['status']=='NEEDS_INPUT','预置必须是实际购买待补对象，不能预置假成功'
    runs=MySqlRunStore(agent);ledger=ConversationStore(agent)
    with agent.connect() as connection:
        value=connection.execute(text('SELECT snapshot FROM agent_service_runs WHERE user_id=:owner AND session_id=:session'),dict(owner=owner,session=seed)).scalar_one()
    state=json.loads(value) if isinstance(value,str) else value
    assert state['intent']=='group_buy_order' and state['status']=='waiting_input' and state['slots'].get('operation')=='purchase'
    assert not any(state.get(key) for key in ('prepared','summary','inFlightWrite','action','plan')),'预置不得复制任何交易授权或复合计划'
    meta=MetaData();sessions=Table('agent_sessions',meta,autoload_with=business)
    with business.connect() as connection:original=dict(connection.execute(select(sessions).where(sessions.c.session_id==seed)).mappings().one())
    events=()
    if protocol=='2.1':
        scope=ConversationScope(user_id=owner,session_id=seed,epoch=original['conversation_epoch']);events=ledger.load_snapshot(scope).events
        assert events,'完整候选的真实前缀不可缺失'
    fixtures=[]
    # 新停点不包含任何Spring确认、订单或历史执行记录；克隆范围只限本次动态账户。
    for _ in range(count):
        session,run,trace,epoch=(str(uuid.uuid4()) for _ in range(4))
        row=copy.deepcopy(original);row.pop('id');row.update(session_id=session,active_run_id=run,trace_id=trace,
            active_run_status='waiting_input',pending_confirmation=None,conversation_epoch=epoch,
            conversation_turn_sequence=1 if protocol=='2.1' else 0,context_protocol_version=protocol)
        snapshot=copy.deepcopy(state);snapshot.update(runId=run,sessionId=session,contextProtocolVersion=protocol)
        for key in ('conversationSource','conversationTraceId','contextVersion','contextBindings','contextClarification'):snapshot.pop(key,None)
        runs.save(snapshot)
        if events:
            scope=ConversationScope(user_id=owner,session_id=session,epoch=epoch);mapping={event.source_id:str(uuid.uuid4()) for event in events}
            # 精确复制公开前缀并重映射来源，避免不同会话共用源ID；原始用户句子和公开停点不变。
            clones=[]
            for event in events:
                data=event.model_dump();data.update(source_id=mapping[event.source_id],run_id=run,trace_id=trace)
                body=canonical(data['body'])
                for old,new in mapping.items():body=body.replace(old,new)
                body=body.replace(state['runId'],run);data['body']=json.loads(body);clones.append(ConversationEvent.model_validate(data))
            assert ledger.append_events(scope,tuple(clones),0).status=='accepted'
        with business.begin() as connection:connection.execute(insert(sessions).values(**row))
        fixtures.append(dict(session=session,run=run))
    return dict(owner=owner,token=token,fixtures=fixtures,source=health.json(),prefix_query='购买套餐',prefix_events=len(events))


async def measure(client,base,token,fixture):
    """先建立真实SSE订阅再计取消；HTTP完成时间与首条有效内容分别由实际收包记录。"""
    headers={'Authorization':'Bearer '+token};session=fixture['session'];first=content=None;started=None
    async def observe():
        """进度不算内容，未知/空事件忽略；只统计本新克隆会话，不重播种子会话响应。"""
        nonlocal first,content
        async with client.stream('GET',base+'/api/agent/sessions/'+session+'/events',headers=headers,timeout=30) as response:
            assert response.status_code==200
            async for line in response.aiter_lines():
                if not line.startswith('data:') or started is None:continue
                elapsed=(time.perf_counter()-started)*1000
                if first is None:first=elapsed
                try:event=json.loads(line[5:])
                except ValueError:continue
                if content is None and is_effective_content(event):content=elapsed
                # 保持订阅至消息HTTP完成，不能在首内容后提前制造传输故障污染性能基线。
    observer=asyncio.create_task(observe());await asyncio.sleep(.05);started=time.perf_counter();error=None;status=None;completed=None
    try:
        response=await client.post(base+'/api/agent/sessions/'+session+'/messages',headers=headers,
            json=dict(text='取消',mode='CONFIRM',clientMessageKey=uuid.uuid4().hex));completed=(time.perf_counter()-started)*1000
        response.raise_for_status();result=response.json();status=result['status']
        assert status=='COMPLETED' and result.get('nextAction')=='cancelled','取消公开兼容状态和动作必须同时正确'
        assert not any(row['type'] in {'intent_decided','tool_result'} for row in result.get('events',[])),'取消不应新增分类或业务调用'
    except Exception as exc:error=type(exc).__name__;completed=completed or (time.perf_counter()-started)*1000
    finally:
        try:
            if content is None:await asyncio.wait_for(asyncio.shield(observer),1)
            else:observer.cancel()
        except (TimeoutError,httpx.HTTPError,AssertionError):observer.cancel()
        await asyncio.gather(observer,return_exceptions=True)
    return dict(session=session,elapsed_ms=completed,first_event_ms=first,first_content_ms=content,status=status,error=error)


def counts(business,owner):
    """读取当前合成账户副作用与工具执行计数，禁止凭回复文字推定没有写入。"""
    with business.connect() as connection:
        return {table:connection.execute(text('SELECT COUNT(*) FROM '+table+' WHERE user_id=:owner'),dict(owner=owner)).scalar_one()
            for table in ('group_buy_orders','refund_requests','complaint_tickets','agent_tool_executions')}


async def run(args):
    """每档固定预热/采样及三批，交替方案顺序降低固定顺序偏差；每批结束立即写证据。"""
    agent,business=databases();output=Path(args.output);assert not output.exists(),'结果必须写新文件，不能覆盖首次失败'
    variants=args.variants.split(',');assert set(variants)<=set(VARIANTS)
    database_controls=mysql_runtime_controls(agent)
    # 本矩阵冻结 160 个连接和双一持久性；实际服务不一致时必须在启动样本前失败，不能写假控制条件。
    assert database_controls==dict(mysql_max_connections=160,
        mysql_durability=dict(innodb_flush_log_at_trx_commit=1,sync_binlog=1)),f'MySQL实际控制条件不符合冻结值：{database_controls}'
    controls=dict(concurrency=[1,5,20],warmup=10,samples=100,batches=3,query='取消',prefix='购买套餐',
        models=0,scope='真实公开网关、无授权等待购买停点；不代表长历史或模型路径',metric_version='control-http-sse-r5',
        variant_order='三阶循环轮换；每个方案三批内各占一次首位、中位和末位',
        hikari_maximum_pool_size=32,hikari_minimum_idle=4,jvm_heap='128m/512m',**database_controls)
    def lifecycle(action,name):
        """可选外部生命周期用于低内存环境；三个方案统一每组冷启动后固定十次预热。

        控制脚本由验收操作者显式指定并另行冻结，不修改业务源码、数据库持久性或采样门槛。
        """
        if args.lifecycle_script:subprocess.run([sys.executable,args.lifecycle_script,action,name],check=True)
    controls['service_lifecycle']='每组冷启动后固定十次预热' if args.lifecycle_script else '三组服务持续运行'
    prepared={}
    for name in variants:
        lifecycle('start',name)
        try:prepared[name]=prepare(name,990,agent,business)
        finally:lifecycle('stop',name)
    offset={name:0 for name in variants};reports=[]
    before={name:counts(business,prepared[name]['owner']) for name in variants}
    try:
        async with httpx.AsyncClient(trust_env=False,timeout=60,limits=httpx.Limits(max_connections=100,max_keepalive_connections=100)) as client:
            for concurrency in (1,5,20):
                for batch in range(3):
                    # 三阶循环轮换平衡逐组冷启动的时间位置；不改变任一方案的预热、样本或门槛。
                    for name in balanced_variant_order(variants,batch):
                        lifecycle('start',name)
                        data=prepared[name];base='http://127.0.0.1:'+str(VARIANTS[name][0]);semaphore=asyncio.Semaphore(concurrency)
                        async def one(fixture):
                            """信号量限制实际正在处理的请求数，不用队列等待混淆服务延迟。"""
                            async with semaphore:return await measure(client,base,data['token'],fixture)
                        fixtures=data['fixtures'][offset[name]:offset[name]+110];offset[name]+=110
                        warm=await asyncio.gather(*(one(value) for value in fixtures[:10]))
                        # 预热失败也必须立即落盘；不能先断言退出导致最后失败组从证据中消失。
                        if any(row['error'] for row in warm):
                            output.parent.mkdir(parents=True,exist_ok=True)
                            output.write_text(json.dumps(dict(controls=controls,reports=reports,
                                sources={key:value['source'] for key,value in prepared.items()},completed=False,
                                stop_reason='warmup_failed',failed_warmup=dict(variant=name,concurrency=concurrency,
                                    batch=batch+1,rows=warm)),ensure_ascii=False,indent=2),encoding='utf-8')
                            raise AssertionError('预热失败已记录，停止后续采样')
                        rows=await asyncio.gather(*(one(value) for value in fixtures[10:]))
                        full=[row['elapsed_ms'] for row in rows];content=[row['first_content_ms'] for row in rows if row['first_content_ms'] is not None]
                        report=dict(variant=name,concurrency=concurrency,batch=batch+1,warmup=10,samples=100,
                            elapsed_ms=dict(p50=quantile(full,.5),p95=quantile(full,.95)),
                            first_content_ms=dict(p50=quantile(content,.5),p95=quantile(content,.95),measured=len(content),unmeasured=100-len(content)),
                            errors=sum(row['error'] is not None for row in rows),warmup_rows=warm,rows=rows,business_before=before[name],business_after=counts(business,data['owner']))
                        reports.append(report)
                        output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(dict(controls=controls,reports=reports,
                            sources={key:value['source'] for key,value in prepared.items()},completed=False),ensure_ascii=False,indent=2),encoding='utf-8')
                        print(json.dumps({key:report[key] for key in ('variant','concurrency','batch','elapsed_ms','first_content_ms','errors')},ensure_ascii=False),flush=True)
                        lifecycle('stop',name)
        assert all(row['business_after']==row['business_before'] for row in reports),'取消负载出现业务或工具增量'
        assert all(row['errors']==0 and row['first_content_ms']['unmeasured']==0 for row in reports),'失败或首内容未测不算性能通过'
        value=json.loads(output.read_text(encoding='utf-8'));value['completed']=True;value['finished_at']=datetime.now(timezone.utc).isoformat();output.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    finally:
        # 任一断言失败也只回收当前任务服务，保留数据库、日志和原始失败结果。
        for name in variants:lifecycle('stop',name)
        agent.dispose();business.dispose()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='CC-10固定三档真实取消控制负载');parser.add_argument('--variants',default='b2,recent,full');parser.add_argument('--output',required=True)
    parser.add_argument('--lifecycle-script',help='显式指定本任务PID校验与真实健康检查脚本；所有方案采用同一启动条件')
    asyncio.run(run(parser.parse_args()))
