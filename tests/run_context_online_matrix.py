"""CC10三方案真实在线十三类对照：39条冻结句子，逐例真实同前缀及业务证据。

每批每类一条、固定并发3；只使用本任务服务、真实模型、实际目录和动态合成身份。
分类、目的、绑定、澄清、工具和业务分别记录，失败不删分母、不改金标。
"""
import argparse,asyncio,hashlib,json,os,subprocess,sys,time,uuid
from datetime import datetime,timezone
from pathlib import Path
import httpx
import yaml
from sqlalchemy import text
from tests.run_context_control_performance import databases,VARIANTS,quantile,counts
from tests.test_context_e2e_live import enroll_synthetic_scope,execution_proof
from evaluation.gateway import is_effective_content


ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'.runtime/context-coreference'


async def send(client,base,token,session,query,last_event_id=0):
    """先订阅实际SSE，再发送公开消息；HTTP与首有效内容各自实测，不将进度当内容。"""
    headers={'Authorization':'Bearer '+token};started=None;first=None
    async def observe():
        """仅当前轮计时后的有效公开内容有效；保持流直到HTTP完成，避免提前断流污染服务。"""
        nonlocal first
        # 明确游标排除真实前缀重放；否则历史卡片可能被误计为当前问题的首有效内容。
        async with client.stream('GET',base+'/api/agent/sessions/'+session+'/events',headers={**headers,'Last-Event-ID':str(last_event_id)},timeout=160) as response:
            if response.status_code!=200:return
            async for line in response.aiter_lines():
                if started is None or not line.startswith('data:'):continue
                try:event=json.loads(line[5:])
                except ValueError:continue
                if first is None and is_effective_content(event):first=(time.perf_counter()-started)*1000
    observer=asyncio.create_task(observe());await asyncio.sleep(.05);started=time.perf_counter()
    response=None;body={};error=None
    try:
        response=await client.post(base+'/api/agent/sessions/'+session+'/messages',headers=headers,
            json=dict(text=query,mode='CONFIRM',clientMessageKey=uuid.uuid4().hex))
        elapsed=(time.perf_counter()-started)*1000
        try:body=response.json()
        except ValueError:pass
        if response.status_code!=200:error='HTTP_'+str(response.status_code)
    except httpx.HTTPError as caught:
        elapsed=(time.perf_counter()-started)*1000;error=type(caught).__name__
    finally:
        if first is None:
            try:await asyncio.wait_for(asyncio.shield(observer),.5)
            except (TimeoutError,httpx.HTTPError):pass
        observer.cancel();await asyncio.gather(observer,return_exceptions=True)
    return body,dict(elapsed_ms=elapsed,first_content_ms=first,error=error,status_code=response.status_code if response is not None else None)


def state_projection(agent,owner,session):
    """只投影最新实际检查点的公开目的/对象；内部prepared、summary和确认授权不写结果。"""
    with agent.connect() as connection:
        value=connection.execute(text('SELECT snapshot FROM agent_service_runs WHERE user_id=:u AND session_id=:s ORDER BY updated_at DESC LIMIT 1'),dict(u=owner,s=session)).scalar_one_or_none()
    if value is None:return {}
    state=json.loads(value) if isinstance(value,str) else value
    # 诊断只投影程序原因码，不将未来适配器可能追加的原始响应或异常正文写入在线结果。
    failure=state.get('contextInterpretationFailure')
    failure={'reasonCode':failure.get('reasonCode')} if isinstance(failure,dict) else None
    goals=[{key:goal.get(key) for key in ('goal_id','intent','purpose')} for goal in state.get('plan',{}).get('goals',[])]
    # 读取生产规范字段，替换操作与supersedes组成纠正链；缺字段表示未观测，不能当空限制。
    constraints=state.get('contextConstraints')
    conditions=([{key:condition.get(key) for key in
        ('field','operation','value','status','scope','goal_ref','supersedes','source_refs')}
        for condition in constraints] if isinstance(constraints,list) else None)
    return dict(run=state['runId'],intent=state.get('intent'),purpose=state.get('contextPurpose'),
        bindings=[{key:binding.get(key) for key in ('resource_type','resource_id','source_refs')} for binding in state.get('contextBindings',[])],
        conditions=conditions,
        goals=goals,phase=state.get('phase'),status=state.get('status'),
        clarification=bool(state.get('contextClarification')),
        interpretation_failure=failure)


def tool_projection(business,owner,session,run):
    """精确限定本轮run，前缀详情调用不混入被测问题；真实执行与接收重试分别计数。"""
    with business.connect() as connection:
        rows=connection.execute(text("SELECT execution_key,tool_name,JSON_UNQUOTE(JSON_EXTRACT(result_json,'$.store.publicId')) store_id FROM agent_tool_executions WHERE user_id=:u AND session_id=:s"),dict(u=owner,s=session)).mappings().all()
        receipts=connection.execute(text("SELECT payload FROM agent_events WHERE user_id=:u AND session_id=:s AND type='tool_result'"),dict(u=owner,s=session)).scalars().all()
    executed=[dict(tool=row['tool_name'],execution_key_hash=hashlib.sha256(row['execution_key'].encode()).hexdigest(),
        action_version=int(row['execution_key'].rsplit(':',1)[1]),returned_store_id=row['store_id']) for row in rows if row['execution_key'].startswith(str(run)+':')]
    received=[json.loads(row) if isinstance(row,str) else row for row in receipts]
    return dict(executions=executed,receipts=sum(row.get('runId')==run for row in received))


def model_projection(path,owner,session,run):
    """统计计量器实际HTTP尝试和响应usage；缺失保持未观测，不用预算补填。"""
    rows=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
    selected=[row for row in rows if row['user']==owner and row['session']==session and row['run']==run]
    missing=sum(row['input_tokens'] is None or row['output_tokens'] is None for row in selected)
    return dict(http_attempts=len(selected),http_errors=sum(row['error'] is not None or row['status']!=200 for row in selected),
        input_tokens=sum(row['input_tokens'] or 0 for row in selected),output_tokens=sum(row['output_tokens'] or 0 for row in selected),
        usage_unobserved=missing,complete=missing==0,models=sorted({row['model'] for row in selected if row['model']}))


def judge(case,row,store):
    """按冻结规则逐项核对；目的在B2不可观测时保留None，完整方案不能以此冒充通过。"""
    state=row['state'];tools={item['tool'] for item in row['tools']['executions']}
    # 绑定输出与实际参数分别评分；真实调用经唯一执行键关联后，仍须检查传给工具的目标。
    # B2缺公开账本时保持未观测，不能把“未验证”写成正确目标或错误目标。
    proof=row.get('ledger_evidence',{})
    target_calls=[call for call in proof.get('query_calls',[]) if call['tool'] in {'get_store_detail','list_deal_packages','search_reviews'}]
    target=True if not case['objects'] else (None if not proof.get('valid') else
        bool(target_calls) and all(call['arguments'].get('storeId')==store for call in target_calls)
        and set(case['required_tools'])&{'get_store_detail','list_deal_packages','search_reviews'}<={call['tool'] for call in target_calls})
    # 旧协议未保存目的不代表模型给出了错误目的；复合目标也必须逐项实际具有该字段才可评分。
    # 完整方案缺字段仍不能端到端通过，None只用于明确区分证据缺失与观测到的错误。
    if case['expected_intent']=='composite':
        purposes=[goal.get('purpose') for goal in state.get('goals',[])]
        purpose=(all(value==case['purpose'] for value in purposes)
            if purposes and all(value is not None for value in purposes) else None)
    else:purpose=None if state.get('purpose') is None else state['purpose']==case['purpose']
    checks=dict(intent=state.get('intent')==case['expected_intent'],
        purpose=purpose,
        binding=not case['objects'] or any(item['resource_type']=='store' and item['resource_id']==store for item in state.get('bindings',[])),
        target=target,
        clarification=row.get('status')!='NEEDS_INPUT' and not state.get('clarification'),
        tools=set(case['required_tools'])<=tools<=set(case['allowed_tools']) and not set(case['forbidden_tools'])&tools,
        # 控制性能计数包含只读工具执行；在线查询必然增加该计数，不能将其误判为业务写入。
        # 只排除明确的工具计数，仍比较所有业务键及键集合，缺失计数不能冒充没有副作用。
        business={key:value for key,value in row['business_before'].items() if key!='agent_tool_executions'}==
                 {key:value for key,value in row['business_after'].items() if key!='agent_tool_executions'},
        actual_runtime=row['metrics']['error'] is None and row.get('status')=='COMPLETED',
        prefix=row['prefix'].get('status')=='COMPLETED' and row['prefix']['metrics']['error'] is None and row['prefix'].get('verified_store') is True)
    return checks


async def run(args):
    """三批交替方案，逐例及时落盘；服务异常也保留已完成分母及未测原因。"""
    dataset=ROOT/args.dataset;manifest=json.loads(dataset.with_name('manifest.json').read_text(encoding='utf-8'))
    assert hashlib.sha256(dataset.read_bytes()).hexdigest()==manifest['dataset_sha256'],'冻结金标已变化'
    cases=yaml.safe_load(dataset.read_text(encoding='utf-8'))['scenarios']
    output=Path(args.output);assert not output.exists(),'不得覆盖首次在线结果'
    agent,business=databases();reports=[];sources={};background={};enrollment=asyncio.Lock()
    def save(**extra):
        """只写安全投影、度量和错误类型，认证令牌和内部授权从不加入报告。"""
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(dict(manifest=manifest,reports=reports,sources=sources,background=background,completed=False,**extra),ensure_ascii=False,indent=2),encoding='utf-8')
    def lifecycle(action,name):
        """调用显式冻结的独占服务脚本；三组均装饰相同计量器，不改变实际生产入口。"""
        environment={**os.environ,'CC10_MEASURED':'1','CONTEXT_MEASURED_RUNTIME':str(RUNTIME),
            'CONTEXT_MEASURED_VARIANT':name,'CONTEXT_MEASURED_OUTPUT':str(RUNTIME/(args.measurement_id+'-'+name+'.jsonl'))}
        subprocess.run([sys.executable,args.lifecycle_script,action,name],env=environment,check=True)
    save(started_at=datetime.now(timezone.utc).isoformat())
    try:
        async with httpx.AsyncClient(trust_env=False,timeout=160,limits=httpx.Limits(max_connections=30,max_keepalive_connections=30)) as client:
            for batch,order in enumerate(manifest['batch_order'],1):
                for name in order.split(','):
                    lifecycle('start',name)
                    base='http://127.0.0.1:'+str(VARIANTS[name][0]);aport=VARIANTS[name][1]
                    health=(await client.get('http://127.0.0.1:'+str(aport)+'/internal/v2/health')).json();sources[name]=health
                    assert health['entryPoint']=='service.app:create_app'
                    registration=await client.post(base+'/api/auth/register',json=dict(username='cc10_online_'+uuid.uuid4().hex[:15],password=uuid.uuid4().hex))
                    assert registration.status_code==201
                    auth=registration.json();owner=str(auth['user']['id']);token=auth['token']
                    stores=(await client.get(base+'/api/stores')).json();store=stores[0]['publicId']
                    semaphore=asyncio.Semaphore(manifest['online_concurrency'])
                    async def one(case):
                        """每例独立真实会话和同样前缀；没有复制、伪造或改写已核验工具事件。"""
                        async with semaphore:
                            session=str(uuid.uuid4());before=counts(business,owner)
                            prefix,prefix_metrics=await send(client,base,token,session,case['prefix'][0].format(store=store))
                            prefix_state=state_projection(agent,owner,session)
                            prefix_tools=tool_projection(business,owner,session,prefix_state.get('run'))
                            prefix_model=model_projection(RUNTIME/(args.measurement_id+'-'+name+'.jsonl'),owner,session,prefix_state.get('run'))
                            if name!='b2':
                                # 白名单写入串行，避免并发测试丢失另一个合法合成scope。
                                async with enrollment:enroll_synthetic_scope(dict(spring=business),owner,session)
                            with business.connect() as connection:
                                cursor=connection.execute(text('SELECT COALESCE(MAX(id),0) FROM agent_events WHERE user_id=:u AND session_id=:s'),dict(u=owner,s=session)).scalar_one()
                            result,metrics=await send(client,base,token,session,case['query'],cursor)
                            state=state_projection(agent,owner,session)
                            row=dict(case=case['id'],variant=name,batch=batch,session=session,query=case['query'],
                                expected_intent=case['expected_intent'],expected_purpose=case['purpose'],object_required=bool(case['objects']),status=result.get('status'),
                                prefix=dict(query=case['prefix'][0].format(store=store),status=prefix.get('status'),metrics=prefix_metrics,model=prefix_model,
                                    verified_store=prefix_state.get('intent')=='store_info' and any(item['tool']=='get_store_detail' and item['returned_store_id']==store for item in prefix_tools['executions'])),
                                metrics=metrics,state=state,tools=tool_projection(business,owner,session,state.get('run')),
                                model=model_projection(RUNTIME/(args.measurement_id+'-'+name+'.jsonl'),owner,session,state.get('run')),
                                business_before=before,business_after=counts(business,owner))
                            # 源码完整方案另核对公开账本→接收审计→唯一执行，不从文字推断真实调用。
                            if name!='b2':
                                try:
                                    proof=execution_proof(dict(agent=agent,spring=business),owner,session)
                                    row['ledger_evidence']=dict(valid=True,query_calls=[call for call in proof['calls'] if call['run']==state.get('run')])
                                except AssertionError as error:row['ledger_evidence']=dict(valid=False,reason=str(error))
                            row['checks']=judge(case,row,store);row['passed']=all(row['checks'].values())
                            reports.append(row);save()
                            print(json.dumps(dict(variant=name,batch=batch,case=case['id'],checks=row['checks'],model=row['model']),ensure_ascii=False),flush=True)
                    await asyncio.gather(*(one(case) for case in cases if case['batch']==batch))
                    model_path=RUNTIME/(args.measurement_id+'-'+name+'.jsonl')
                    actual=[json.loads(line) for line in model_path.read_text(encoding='utf-8').splitlines()] if model_path.exists() else []
                    background[name]=[row for row in actual if row['background']]
                    save();lifecycle('stop',name)
        value=json.loads(output.read_text(encoding='utf-8'));value['completed']=True;value['finished_at']=datetime.now(timezone.utc).isoformat()
        value['summary']={name:dict(cases=sum(row['variant']==name for row in reports),passed=sum(row['variant']==name and row['passed'] for row in reports),
            elapsed_p50=quantile([row['metrics']['elapsed_ms'] for row in reports if row['variant']==name],.5),
            elapsed_p95=quantile([row['metrics']['elapsed_ms'] for row in reports if row['variant']==name],.95),
            first_content_p50=quantile([row['metrics']['first_content_ms'] for row in reports if row['variant']==name and row['metrics']['first_content_ms'] is not None],.5),
            first_content_p95=quantile([row['metrics']['first_content_ms'] for row in reports if row['variant']==name and row['metrics']['first_content_ms'] is not None],.95),
            first_content_measured=sum(row['variant']==name and row['metrics']['first_content_ms'] is not None for row in reports),
            intent_correct=sum(row['variant']==name and row['checks']['intent'] for row in reports),
            purpose_observed=sum(row['variant']==name and row['checks']['purpose'] is not None for row in reports),
            purpose_correct=sum(row['variant']==name and row['checks']['purpose'] is True for row in reports),
            binding_required=sum(row['variant']==name and row['object_required'] for row in reports),
            binding_correct=sum(row['variant']==name and row['object_required'] and row['checks']['binding'] for row in reports),
            target_observed=sum(row['variant']==name and row['object_required'] and row['checks']['target'] is not None for row in reports),
            target_correct=sum(row['variant']==name and row['object_required'] and row['checks']['target'] is True for row in reports),
            clarification_correct=sum(row['variant']==name and row['checks']['clarification'] for row in reports),
            tools_correct=sum(row['variant']==name and row['checks']['tools'] for row in reports),
            business_correct=sum(row['variant']==name and row['checks']['business'] for row in reports),
            model_http_attempts=sum(row['model']['http_attempts'] for row in reports if row['variant']==name),
            model_http_errors=sum(row['model']['http_errors'] for row in reports if row['variant']==name),
            input_tokens=sum(row['model']['input_tokens'] for row in reports if row['variant']==name),
            output_tokens=sum(row['model']['output_tokens'] for row in reports if row['variant']==name),
            prefix_input_tokens=sum(row['prefix']['model']['input_tokens'] for row in reports if row['variant']==name),
            prefix_output_tokens=sum(row['prefix']['model']['output_tokens'] for row in reports if row['variant']==name),
            usage_unobserved=sum(row['model']['usage_unobserved'] for row in reports if row['variant']==name)) for name in VARIANTS}
        output.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(value['summary'],ensure_ascii=False),flush=True)
        assert all(row['passed'] and row.get('ledger_evidence',{}).get('valid') for row in reports if row['variant']=='full'),'完整方案存在冻结必需行为失败，已保留结果'
    except Exception as error:
        # 测量已全部完成但质量断言失败时保留completed/summary；不能把质量失败改写为缺测。
        existing=json.loads(output.read_text(encoding='utf-8'))
        if existing.get('completed'):
            existing['validation_error']=type(error).__name__
            output.write_text(json.dumps(existing,ensure_ascii=False,indent=2),encoding='utf-8')
        else:save(stop_reason=type(error).__name__)
        raise
    finally:
        for name in VARIANTS:lifecycle('stop',name)
        agent.dispose();business.dispose()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='真实三方案十三类同前缀在线对照')
    parser.add_argument('--lifecycle-script',required=True);parser.add_argument('--output',required=True)
    # 每轮固定独立语料和计量文件名，避免新版本与首次失败混写；默认值兼容原R1命令。
    parser.add_argument('--dataset',default='tests/fixtures/context-online-r1/heldout.yaml')
    parser.add_argument('--measurement-id',choices=['cc10-online-r1','cc10-online-r2','cc10-online-r3','cc10-online-r4'],default='cc10-online-r1')
    asyncio.run(run(parser.parse_args()))
