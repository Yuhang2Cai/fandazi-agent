"""AG08真实目标小冒烟：正式网关、生产模型/工具及双库回读；每阶段失败停批且不重发业务请求。"""
import hashlib
import json
from pathlib import Path
import time
import uuid
import httpx
import psutil
import pymysql
from conversation.models import ConversationScope
from conversation.tasks import digest
from tests.knowledge.private_mysql import ROOT


def main(attempt='r1'):
    """先无工具建立合成session再登记原epoch，顺序验证2.2单知识与2.3知识/订单组合。"""
    if attempt not in {'r1','r2','r3','r4','r5','r6'}:raise ValueError('未登记的真实目标轮次')
    prefix='goal-live-'+attempt
    cases=[dict(id='G1',query='退款申请需要满足哪些条件？',protocol='2.2',tools=['query_faq']),
           dict(id='G2',query='请说明退款申请条件，并查询我的全部订单。',protocol='2.3',tools=['query_faq','list_user_orders'])]
    # r2单知识已完成但审计回读键用错，原请求修正回读另存；r3只推进尚未发送的复合观察，不重跑单知识。
    if attempt=='r3':cases=cases[1:]
    freeze=ROOT/(prefix+'-freeze.json')
    with freeze.open('x',encoding='utf-8') as stream:
        json.dump(dict(cases=cases,expected='COMPLETED、指定真实工具、审核原文、持久原许可、正确协议及节点目标、无新业务写',
            timeout_seconds=120,role='开发前置，非正式留出',manifests={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
                for name in (['backend-runtime-r8-manifest.json','agent-runtime-r11-manifest.json','goal-deployment-r1/manifest.json']
                    if attempt=='r6' else ['backend-runtime-r4-manifest.json','agent-runtime-r4-manifest.json' if attempt in {'r4','r5'} else 'agent-runtime-r3-manifest.json','goal-deployment-r1/manifest.json'])}),stream,ensure_ascii=False,indent=2)
    # r6是总截止/初始化失败修复候选的小冒烟，旧样本与旧运行身份一律保留，不混算耗时。
    agent_attempt='r16' if attempt=='r6' else 'r6' if attempt=='r1' else 'r8' if attempt in {'r4','r5'} else 'r7'
    identity=json.loads((ROOT/('agent-process-'+agent_attempt+'.json')).read_text('utf-8'))
    parent=psutil.Process(identity['pid'])
    observed=[dict(pid=p.pid,create_time=p.create_time(),exe=p.exe(),cwd=p.cwd(),cmdline=p.cmdline()) for p in [parent,*parent.children(recursive=True)]]
    observed_file=ROOT/('agent-process-'+agent_attempt+'-observed.json')
    if observed_file.exists():
        if json.loads(observed_file.read_text('utf-8'))!=observed:raise RuntimeError('Agent进程身份已变化')
    else:observed_file.write_text(json.dumps(observed,indent=2),'utf-8')
    private=json.loads((ROOT/'mysql-private.json').read_text('utf-8'))
    db=pymysql.connect(host='127.0.0.1',port=19336,user=private['username'],password=private['password'],database='fandazi_ai',
        autocommit=True,charset='utf8mb4',cursorclass=pymysql.cursors.DictCursor)
    def query(sql,args=()):
        """仅用参数化SELECT回读本轮scope，不伪造任务成功或直接写业务表。"""
        with db.cursor() as cursor:cursor.execute(sql,args);return cursor.fetchall()
    results=[];failure=None
    with (ROOT/(prefix+'.jsonl')).open('x',encoding='utf-8') as evidence:
        def save(row):
            """即时落盘脱敏合成结果，保留首次失败和已经取得的业务事实。"""
            evidence.write(json.dumps(row,ensure_ascii=False,default=str)+'\n');evidence.flush();results.append(row)
            print(json.dumps({key:row[key] for key in ('id','passed','http','elapsed_ms') if key in row}),flush=True)
        try:
            with httpx.Client(trust_env=False,timeout=120) as client:
                health=client.get('http://127.0.0.1:19391/internal/v2/health');health.raise_for_status()
                credentials=json.loads((ROOT/'test-user-private.json').read_text('utf-8'))
                login=client.post('http://127.0.0.1:19380/api/auth/login',json={key:credentials['credentials'][key] for key in ('username','password')});login.raise_for_status()
                credentials['auth']=login.json()
                with (ROOT/(prefix+'-user-private.json')).open('x',encoding='utf-8') as output:json.dump(credentials,output)
                headers=dict(Authorization='Bearer '+credentials['auth']['token'])
                for case in cases:
                    session='ag08-goal-'+uuid.uuid4().hex
                    url='http://127.0.0.1:19380/api/agent/sessions/'+session
                    # 正常无工具问候创建真实会话；随后从主库读epoch登记白名单，不能猜身份或给任意会话授权。
                    greeting=client.post(url+'/task-inputs',headers=headers,json=dict(schemaVersion='2.2',requestId=str(uuid.uuid4()),text='你好',clientCapabilities=['GOAL_RECOVERY_V1']))
                    if greeting.status_code!=200:save(dict(id=case['id']+'-greeting',passed=False,http=greeting.status_code,response=greeting.json()));raise RuntimeError('问候前置HTTP失败')
                    owner=query('SELECT user_id,conversation_epoch FROM agent_sessions WHERE session_id=%s',(session,))[0]
                    scope=ConversationScope(user_id=str(owner['user_id']),session_id=session,epoch=owner['conversation_epoch'])
                    path=ROOT/'goal-deployment-r1/synthetic-scopes.json';allow=json.loads(path.read_text('utf-8'))
                    allow['scope_keys'].append(scope.key);path.write_text(json.dumps(allow),'utf-8')
                    baseline=query('SELECT (SELECT COUNT(*) FROM group_buy_orders WHERE user_id=%s) AS orders,(SELECT COUNT(*) FROM complaint_tickets WHERE user_id=%s) AS complaints', (owner['user_id'],owner['user_id']))
                    started=time.perf_counter()
                    request_id=str(uuid.uuid4())
                    response=client.post(url+'/task-inputs',headers=headers,json=dict(schemaVersion='2.2',requestId=request_id,text=case['query'],clientCapabilities=['GOAL_RECOVERY_V1']))
                    elapsed=round((time.perf_counter()-started)*1000,2)
                    row=dict(id=case['id'],session=session,request_id=request_id,http=response.status_code,elapsed_ms=elapsed,response=response.json())
                    row['tasks']=query('SELECT conversation_task_id,protocol_version,intent,goal_revision,plan_revision,goal_projection_json FROM agent_conversation_tasks WHERE session_id=%s',(session,))
                    row['tools']=query('SELECT execution_key,tool_name,result_json,knowledge_goal_fence FROM agent_tool_executions WHERE session_id=%s',(session,))
                    row['events']=query("SELECT type,knowledge_delivery_ref,knowledge_delivery_scope_count,payload FROM agent_events WHERE session_id=%s AND type='run_completed'",(session,))
                    row['permits']=query('SELECT p.permit_id,p.delivery_ref,p.sources_json FROM knowledge_delivery_permits p JOIN knowledge_bindings b ON b.execution_key=p.execution_key WHERE b.session_id=%s',(session,))
                    # 上下文开启必须逐原消息来源查到分类审计；旧缺列失败不回填，不能以最终回答替代可观测性。
                    # 受理前分类使用生产确定性临时来源，正式turn的UUID来源尚未产生；两者不能误当同一个字段。
                    ephemeral='input-'+digest([scope.key,request_id])[:40]
                    classification_trace=str(uuid.uuid5(uuid.NAMESPACE_URL,ephemeral))
                    row['audits']=query("SELECT trace_id,final_intent,source,template_version FROM dianping_intent.intent_decision_audit WHERE trace_id=%s AND JSON_UNQUOTE(JSON_EXTRACT(context_ref_json,'$.source_id'))=%s AND query_text=%s",(classification_trace,'source-'+ephemeral,case['query']))
                    after=query('SELECT (SELECT COUNT(*) FROM group_buy_orders WHERE user_id=%s) AS orders,(SELECT COUNT(*) FROM complaint_tickets WHERE user_id=%s) AS complaints',(owner['user_id'],owner['user_id']))
                    faq=[r for action in row['tools'] if action['tool_name']=='query_faq' for r in json.loads(action['result_json']).get('faqs',[])]
                    row['passed']=bool(response.status_code==200 and row['response'].get('status')=='COMPLETED'
                        and set(case['tools'])=={item['tool_name'] for item in row['tools']} and len(row['tasks'])==1
                        and row['tasks'][0]['protocol_version']==case['protocol'] and faq and row['permits']
                        and all(item['answer'] in row['response'].get('message','') for item in faq) and baseline==after and len(row['audits'])==1)
                    if case['protocol']=='2.3':
                        groups=[set(json.loads(item['knowledge_goal_fence'])['goalIds']) for item in row['tools']]
                        row['passed']=row['passed'] and all(len(group)==1 for group in groups) and groups[0]!=groups[1]
                    save(row)
                    if not row['passed']:raise RuntimeError('真实组合未满足冻结预期')
        except Exception as error:
            failure=dict(type=type(error).__name__,message=str(error)[:250])
            save(dict(id='failure',passed=False,failure=failure))
        finally:db.close()
    summary=dict(planned=cases,executed=len([r for r in results if r['id'] in {'G1','G2'}]),
        passed=sum(r.get('passed',False) for r in results),failure=failure)
    (ROOT/(prefix+'-summary.json')).write_text(json.dumps(summary,ensure_ascii=False,indent=2),'utf-8')
    return 0 if failure is None else 2


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='固定真实目标探针，不覆盖原失败')
    parser.add_argument('--attempt',default='r1')
    raise SystemExit(main(parser.parse_args().attempt))
