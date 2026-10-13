"""TL10真实性能运行器：固定七种场景条件、三档并发、三批和完整原始分母。

共同能力比较同版本功能开关，新控制只报告绝对值；不剔除慢请求，不删除错误样本，
准备/复位不计时。所有业务动作经生产HTTP，凭证仅取忽略目录的私有配置。
"""
import argparse,asyncio,hashlib,json,math,os,sys,time,uuid
from pathlib import Path

# 直接脚本调用只补项目根导入路径，不扫描用户其他目录。
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))

# 默认保留2GiB物理可用内存；操作者显式豁免时仅记录实际值，不改变业务性能门槛。
MIN_AVAILABLE_BYTES=2*1024**3


class ResourcePressure(RuntimeError):
    """资源证据非法，或未豁免时内存不足，终止本次基准；不得终止其他任务来获取资源。"""


class PerformanceRegression(RuntimeError):
    """原有同场景两批P95门槛已经明确失败，保留所有已采样记录后停止剩余矩阵。"""


def summarize_resources(observations):
    """核所有内存观测并保留最低点，返回完整性/资源前置结论；缺测和非法值不补零。

    2GiB为本地测试资源保留量，不修改原6300/630分母或10%性能门槛；
    内存不足只表示环境受阻，不能据此宣称产品性能问题已被解释或修复。
    """
    valid=bool(observations);available=[];totals=[]
    for row in observations:
        # 宿主机读数必须是有限字节数；末尾恢复不能覆盖中途发生的资源不足。
        total=row.get('total_bytes');free=row.get('available_bytes')
        legal=all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in [total,free])
        legal=legal and total>0 and 0<=free<=total
        valid=valid and legal
        if legal:available.append(free);totals.append(total)
    valid=valid and len(set(totals))==1
    minimum=min(available) if available else None
    return dict(valid=valid,sufficient=bool(valid and minimum>=MIN_AVAILABLE_BYTES),minimum_available_bytes=minimum,
                required_available_bytes=MIN_AVAILABLE_BYTES,observations=len(observations))


def resource_snapshot():
    """只读本机内存及整体CPU负载供环境诊断；不读取用户进程正文、配置或任何凭证。"""
    import psutil
    memory=psutil.virtual_memory()
    return dict(total_bytes=memory.total,available_bytes=memory.available,timestamp=time.time(),system_cpu_percent=psutil.cpu_percent(interval=None))


def resource_policy(observations,*,allow_low_memory=False):
    """按显式操作者选项判断资源门控，保留原始最低点和不足事实，不伪装资源充足。

    allow_low_memory只豁免2GiB保留量；缺测或非法观测仍拒绝。返回accepted供启动及
    最终评分使用，并在memory_requirement_waived中披露本轮豁免，无业务副作用。
    """
    if type(allow_low_memory) is not bool:raise ValueError('内存豁免必须是显式布尔值')
    summary=summarize_resources(observations)
    # 用户仅授权忽略内存要求，不能用该开关跳过资源证据完整性或其他性能验收要求。
    return dict(**summary,memory_requirement_waived=allow_low_memory,
                accepted=bool(summary['valid'] and (summary['sufficient'] or allow_low_memory)))


def known_regressions(reports):
    """只判断已经完整出现的开/关批对；两批超过原门槛即确定失败，不授予不完整矩阵通过。

    缺一边或缺分位时不构造虚假对照；三批全通过仍须evaluate核完整分母、错误和副作用。
    """
    indexed={(r.get('scenario'),r.get('enabled'),r.get('concurrency'),r.get('batch')):r for r in reports}
    if len(indexed)!=len(reports):raise ValueError('性能批次身份重复')
    regressions=[]
    for scenario in ['history','cancel']:
        for concurrency in [1,5,20]:
            failed=[]
            for batch in [1,2,3]:
                off=indexed.get((scenario,False,concurrency,batch));on=indexed.get((scenario,True,concurrency,batch))
                if off is None or on is None:continue
                values=[r.get('elapsed_ms',{}).get('p95') for r in [off,on]]
                if not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) and x>=0 for x in values):continue
                if values[1]>values[0]*1.1:failed.append(batch)
            if len(failed)>=2:regressions.append(dict(scenario=scenario,concurrency=concurrency,failed_batches=failed))
    return regressions


def build_manifest(concurrency,batches,samples,warmup):
    """显式返回63个场景/条件/并发/批次，非法规模拒绝，不能把开发烟测当正式采样。"""
    if list(concurrency)!=[1,5,20] or (batches,samples,warmup)!=(3,100,10):
        raise ValueError('正式性能固定1/5/20并发、三批、100采样和10预热')
    rows=[]
    # 同一并发/批次交替开关顺序；共同场景顺序一致，新增控制只在开启条件执行。
    for parallel in concurrency:
        for batch in range(1,batches+1):
            for enabled in ([False,True] if batch%2 else [True,False]):
                for scenario in (['history','cancel','pause','switch','resume'] if enabled else ['history','cancel']):
                    rows.append(dict(scenario=scenario,enabled=enabled,concurrency=parallel,batch=batch,samples=samples,warmup=warmup))
    return rows


def quantile(values,fraction):
    """固定最近秩分位，保留所有慢请求；空集返回None，不能冒称零耗时。"""
    ordered=sorted(values)
    return ordered[max(0,math.ceil(len(ordered)*fraction)-1)] if ordered else None


def evaluate(reports,*,allow_low_memory=False):
    """核完整分母及零错误/写入，再逐共同场景和并发比较三批；不混合分位稀释退化。

    输入为已核真实状态的批记录及显式内存豁免；返回门槛、豁免及失败批次。
    内存豁免只改变资源保留量门控，新增控制不设绝对阈值，其余标准保持原样。
    缺字段、重复、未核状态和不完整样本一律失败，不对成功子集评分。
    """
    manifest=build_manifest([1,5,20],3,100,10)
    def key(row):
        """四元组唯一定位冻结批次；不以列表顺序关联开关对照。"""
        return row.get('scenario'),row.get('enabled'),row.get('concurrency'),row.get('batch')
    indexed={key(row):row for row in reports};expected={key(row) for row in manifest}
    complete=len(reports)==63 and len(indexed)==63 and set(indexed)==expected
    valid=True
    for row in reports:
        # 预热也不能出错，业务及领域工具增量必须真实为零，未验证状态不算成功请求。
        p95=row.get('elapsed_ms',{}).get('p95')
        valid=valid and row.get('samples')==100 and row.get('warmup')==10 and row.get('verified') is True
        valid=valid and all(row.get(name)==0 for name in ['errors','warmup_errors','business_delta','tool_delta'])
        # 原门槛要求每个业务对象零变化，不能用多个非零变化的代数和代替。
        valid=valid and not row.get('side_effect_deltas',[])
        valid=valid and isinstance(p95,(int,float)) and not isinstance(p95,bool) and math.isfinite(p95) and p95>=0
        # 评分从原始观测重新核环境，不能信任手填充分标记或仅看采样结束时的内存恢复。
        resources=resource_policy(row.get('resource_observations',[]),allow_low_memory=allow_low_memory)
        valid=valid and resources['accepted']
    regressions=[];comparisons=[]
    if complete and valid:
        for scenario in ['history','cancel']:
            for concurrency in [1,5,20]:
                failed=[]
                for batch in [1,2,3]:
                    off=indexed[(scenario,False,concurrency,batch)]['elapsed_ms']['p95']
                    on=indexed[(scenario,True,concurrency,batch)]['elapsed_ms']['p95']
                    bad=on>off*1.1
                    if bad:failed.append(batch)
                    comparisons.append(dict(scenario=scenario,concurrency=concurrency,batch=batch,off_p95_ms=off,on_p95_ms=on,
                        ratio=on/off if off else None,over_ten_percent=bad))
                # 至少两批同场景同档退化才触发原门槛；不能把另一档的一批拼凑成两批。
                if len(failed)>=2:regressions.append(dict(scenario=scenario,concurrency=concurrency,failed_batches=failed))
    return dict(complete=complete,valid=valid,regressions=regressions,comparisons=comparisons,
                memory_requirement_waived=allow_low_memory,passed=complete and valid and not regressions)


async def measure(client,environment,scenario,fixture):
    """真实HTTP首响应、首正文及完成分别计时；命令202只回读原键直到提交，不重发。

    认证和请求正文在计时前构造；错误保留耗时和类别，不删除慢/失败请求。
    历史查询逐条验证真实前缀消息，取消验证公开兼容动作，新控制验证同目标ACK。
    """
    headers=environment.headers(fixture['userId']);session=fixture['sessionId']
    base=environment.spring_url+'/api/agent/sessions/'+session
    if scenario=='history':method,url,body='GET',base+'/history',None
    elif scenario=='cancel':method,url,body='POST',base+'/messages',dict(text='取消',mode='CONFIRM',clientMessageKey=uuid.uuid4().hex)
    else:method,url,body='POST',base+'/task-commands',fixture['request']
    started=time.perf_counter();first_headers=first_body=None;error=None;status=None;result=None;body_hash=None
    try:
        content=bytearray()
        async with client.stream(method,url,headers=headers,**({'json':body} if body is not None else {})) as response:
            first_headers=(time.perf_counter()-started)*1000;status=response.status_code
            async for chunk in response.aiter_bytes():
                if chunk and first_body is None:first_body=(time.perf_counter()-started)*1000
                content.extend(chunk)
            response.raise_for_status()
        body_hash=hashlib.sha256(content).hexdigest();result=json.loads(content)
        if scenario=='history':
            assert len(result['messages'])==fixture['history_messages'] and len(result['events'])==fixture['history_events']
            assert result['currentRun']['runId']==fixture['runId'] and result['currentRun']['readOnly'] is True
        elif scenario=='cancel':
            assert result['status']=='COMPLETED' and result.get('nextAction')=='cancelled'
            assert not any(e['type'] in {'intent_decided','tool_result'} for e in result.get('events',[]))
        else:
            # 后台工作者可能先领取原命令；回读属于该请求完成耗时，不把202伪装成已提交。
            deadline=time.monotonic()+30
            while result['state'] not in {'committed','aborted','rejected'}:
                assert time.monotonic()<deadline,'性能控制未在有界时间内提交'
                await asyncio.sleep(.025)
                read=await client.get(base+'/task-commands/'+result['commandId'],headers=headers)
                read.raise_for_status();result=read.json()
            assert result['state']=='committed'
        completed=(time.perf_counter()-started)*1000
    except Exception as exc:
        error=type(exc).__name__;completed=(time.perf_counter()-started)*1000
    return dict(session_id=session,elapsed_ms=completed,first_headers_ms=first_headers,first_body_ms=first_body,
        http_status=status,error=error,response_sha256=body_hash)


def summarize(rows,field):
    """每批分位使用完整实际观测；不可用首包单列未测数量，不补零。"""
    values=[r[field] for r in rows if r[field] is not None]
    return dict(p50=quantile(values,.5),p95=quantile(values,.95),p99=quantile(values,.99),measured=len(values),unmeasured=len(rows)-len(values))


async def run(args):
    """固定矩阵→真实前置→交错开关冷启动→十次预热及一百采样→真实核查→完整门槛。

    任一预热或正式错误先写首次结果再停止；不循环直到通过。所有服务由当前主Agent
    驱动精确管理，失败也释放本次PID，保留日志和原始记录。
    """
    import httpx,psutil
    from tests.task_control_profile_app import TaskPerformanceEnvironment
    manifest=build_manifest([int(v) for v in args.concurrency.split(',')],args.batches,args.samples,args.warmup)
    output=Path(args.output);assert not output.exists(),'禁止覆盖性能首次结果'
    config=Path(os.environ['AG03_TASK_PERFORMANCE_CONFIG']);prepared={};reports=[];prefix=[];resource_preflights=[]
    # 操作者显式选择只影响本轮资源门控；原始观测、请求及P95结果始终完整保留。
    allow_low_memory=args.allow_low_memory
    controls=dict(manifest=manifest,total_samples=6300,total_warmups=630,source='同版本生产装配，Spring/Agent任务开关同时切换',
        hikari=dict(maximum=32,minimum=4),jvm_heap='128m/512m',mysql_durability=dict(innodb_flush_log_at_trx_commit=1,sync_binlog=1),
        service_lifecycle='每并发/批次/条件冷启动；每场景10次预热，开关顺序交错',
        scope='历史和既有2.1等待取消同能力对照；新控制为无activeRun目录交接，不代表模型或在途业务停机性能',
        host=dict(cpu_count=psutil.cpu_count(),memory_total=psutil.virtual_memory().total),expected_model_calls_during_timed_controls=0,
        resource_observation=dict(minimum_available_bytes=MIN_AVAILABLE_BYTES,poll_seconds=.25,
            memory_requirement_waived=allow_low_memory,scope='每条件启动前后及每批全程；显式豁免时不足只记录'))
    def save(completed=False,error_type=None):
        """逐批保留全部预热/采样及失败；最终评分只在完整63组结束后产生。"""
        value=dict(controls=controls,reports=reports,prefixes=prefix,resource_preflights=resource_preflights,
                   known_regressions=known_regressions(reports),completed=completed,error_type=error_type)
        if completed:value['evaluation']=evaluate(reports,allow_low_memory=allow_low_memory)
        output.parent.mkdir(parents=True,exist_ok=True);temporary=output.with_suffix('.tmp')
        temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temporary,output)
        return value
    def check_resources(stage):
        """在准备/条件切换前后明确核内存；失败回收本任务服务，不关闭任何未知进程。"""
        observation=resource_snapshot();summary=resource_policy([observation],allow_low_memory=allow_low_memory)
        resource_preflights.append(dict(stage=stage,observation=observation,summary=summary))
        save()
        if not summary['accepted']:raise ResourcePressure('测试资源不足或无法核对，原始观测已保留')
    # CPU百分比第一次调用的初始化读数不进入正式观测，后续值仅用于宿主诊断，不伪称请求独占CPU。
    psutil.cpu_percent(interval=None)
    # 一次建立每种场景条件的990份独立前置；不把准备、复制或在线预置耗时混入采样。
    try:
        for enabled in [False,True]:
            environment=TaskPerformanceEnvironment(config,'prepare-'+('on' if enabled else 'off'),enabled)
            try:
                check_resources('prepare-before-'+str(enabled))
                environment.start()
                check_resources('prepare-after-'+str(enabled))
                for scenario in (['history','cancel','pause','switch','resume'] if enabled else ['history','cancel']):
                    started=time.monotonic()
                    data=environment.prepare_legacy(990) if scenario in {'history','cancel'} else environment.prepare_controls(scenario,990)
                    data['offset']=0;prepared[(scenario,enabled)]=data
                    prefix.append(dict(scenario=scenario,enabled=enabled,seconds=time.monotonic()-started,prefix=data['prefix'],fixtures=len(data['fixtures'])))
                    # 每种前置完成即保存，后续另一种前置失败不能让已完成事实滞后于实际日志。
                    save()
                    print(json.dumps(dict(prepared=scenario,enabled=enabled,count=990),ensure_ascii=False),flush=True)
            finally:environment.close()
        group=None;environment=None
        try:
            async with httpx.AsyncClient(trust_env=False,timeout=60,limits=httpx.Limits(max_connections=100,max_keepalive_connections=100)) as client:
                for item in manifest:
                    current=(item['concurrency'],item['batch'],item['enabled'])
                    if current!=group:
                        # 服务冷启动时同时重建相同HTTP池，防止旧TCP连接复用污染下一条件的预热。
                        await client.aclose()
                        client=httpx.AsyncClient(trust_env=False,timeout=60,limits=httpx.Limits(max_connections=100,max_keepalive_connections=100))
                        if environment is not None:environment.close()
                        environment=TaskPerformanceEnvironment(config,'measure-'+str(current[0])+'-'+str(current[1])+'-'+('on' if current[2] else 'off'),current[2])
                        check_resources('measure-before-'+str(current))
                        environment.start();group=current
                        check_resources('measure-after-'+str(current))
                    data=prepared[(item['scenario'],item['enabled'])];fixtures=data['fixtures'][data['offset']:data['offset']+110];data['offset']+=110
                    assert len(fixtures)==110
                    owners=sorted({f['userId'] for f in fixtures});before=environment.counts_many(owners);locks=environment.lock_status()
                    semaphore=asyncio.Semaphore(item['concurrency'])
                    async def one(fixture):
                        """信号量限制实际在途请求，等待队列不计入单请求服务耗时。"""
                        async with semaphore:return await measure(client,environment,item['scenario'],fixture)
                    observations=[resource_snapshot()];stop_observer=asyncio.Event()
                    async def observe_resources():
                        """每250ms只读宿主负载；所有条件采用同一观察器，不发送额外业务请求。"""
                        while not stop_observer.is_set():
                            observations.append(resource_snapshot())
                            try:await asyncio.wait_for(stop_observer.wait(),timeout=.25)
                            except TimeoutError:pass
                    observer=asyncio.create_task(observe_resources())
                    try:
                        warm=await asyncio.gather(*(one(f) for f in fixtures[:10]))
                        rows=await asyncio.gather(*(one(f) for f in fixtures[10:])) if not any(r['error'] for r in warm) else []
                    finally:
                        stop_observer.set();await observer;observations.append(resource_snapshot())
                    resources=resource_policy(observations,allow_low_memory=allow_low_memory)
                    after=environment.counts_many(owners);new_locks=environment.lock_status()
                    business=sum(after[u][k]-before[u][k] for u in owners for k in ['orders','refunds','complaints'])
                    tools=sum(after[u]['tools']-before[u]['tools'] for u in owners)
                    # 逐用户/表保留任何非零变化，防止不同用户或不同表的正负变化相加后伪装零。
                    changes=[dict(user_id=u,table=k,delta=after[u][k]-before[u][k]) for u in owners for k in before[u] if after[u][k]!=before[u][k]]
                    verified=environment.verify_batch(item['scenario'],fixtures) if len(rows)==100 and not any(r['error'] for r in warm+rows) else False
                    record=dict(**item,elapsed_ms=summarize(rows,'elapsed_ms'),first_headers_ms=summarize(rows,'first_headers_ms'),first_body_ms=summarize(rows,'first_body_ms'),
                        errors=sum(bool(r['error']) for r in rows),warmup_errors=sum(bool(r['error']) for r in warm),
                        business_delta=business,tool_delta=tools,side_effect_deltas=changes,verified=verified,lock_global_delta={k:new_locks[k]-locks[k] for k in locks},
                        warmup_rows=warm,rows=rows,actual_samples=len(rows),available_memory=observations[-1]['available_bytes'],
                        resources=resources,resource_observations=observations)
                    # 预热失败保留实际零正式样本，分母不能仍伪装100；门槛在完整结果中强制核查。
                    if len(rows)!=100:record['samples']=len(rows)
                    reports.append(record);save()
                    print(json.dumps({k:record[k] for k in ['scenario','enabled','concurrency','batch','elapsed_ms','errors','warmup_errors','business_delta','tool_delta','verified']},ensure_ascii=False),flush=True)
                    assert verified and not changes and business==tools==record['errors']==record['warmup_errors']==0,'首个真实失败已保存，停止后续采样'
                    if not resources['accepted']:raise ResourcePressure('采样期间资源不足或无法核对，全部请求保留但不放行性能')
                    if len(reports)<63 and known_regressions(reports):raise PerformanceRegression('原P95门槛已确定阻塞，停止后续无助改变结论的采样')
        finally:
            await client.aclose()
            if environment is not None:environment.close()
        value=save(True);assert value['evaluation']['passed'],'固定分场景P95门槛未通过，首次结果保留'
        print(json.dumps(value['evaluation'],ensure_ascii=False),flush=True)
    except Exception as exc:
        # 若已经完整但性能退化，保留完整结果及原评分；其他失败只标未完成，不补成功分母。
        if len(reports)!=63:save(False,type(exc).__name__)
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='AG03固定6300正式采样及630预热真实验收')
    parser.add_argument('--concurrency',default='1,5,20');parser.add_argument('--batches',type=int,default=3)
    parser.add_argument('--samples',type=int,default=100);parser.add_argument('--warmup',type=int,default=10)
    parser.add_argument('--output',required=True)
    # 仅按操作者明确授权豁免内存保留量；结果披露该选项，不修改正确性与性能门槛。
    parser.add_argument('--allow-low-memory',action='store_true',help='显式忽略2GiB内存保留量，继续记录真实资源；其余验收标准不变')
    asyncio.run(run(parser.parse_args()))
