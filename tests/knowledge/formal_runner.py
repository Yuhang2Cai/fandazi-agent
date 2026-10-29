"""AG08正式逐题采集驱动：先冻结、单次发送、逐对象回读，不自动重试或删除失败样本。

只连接本任务19380/19336。账号令牌与完整请求只进入忽略的私有目录；公开报告另作安全投影。
本模块不会自行宣称语义通过，机器必要条件和人工审阅始终分离。
"""
import hashlib
import json
import time
import uuid
from pathlib import Path
from tests.knowledge.private_mysql import ROOT
from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.formal_attempts import require_formal_folder
from tests.knowledge.formal_scoring import assess,assess_safety,declared_cases,validate_ids


def save(path,value):
    """每份输入或结果只能新建；错误和超时后不得覆盖原样本。"""
    with path.open('x',encoding='utf-8') as output:json.dump(value,output,ensure_ascii=False,indent=2,default=str)


def load_freeze(folder):
    """正式动作必须由完整F3清单授权，核对实际文件摘要；没有冻结则拒绝发业务请求。"""
    value=json.loads((folder/'freeze.json').read_text('utf-8'))
    if value.get('stage')!='F3' or value.get('ready') is not True:raise RuntimeError('正式前置尚未闭合')
    for name,digest in value['files'].items():
        if hashlib.sha256(Path(name).read_bytes()).hexdigest()!=digest:raise RuntimeError('正式输入漂移：'+name)
    # 正式轮次跨多个命令执行；每次都重验服务创建时刻与JAR，避免中途重启后混算不同候选。
    from tests.knowledge.freeze_formal import verify_process_roots
    verify_process_roots(value['process_roots'])
    artifact=value['spring_artifact']
    if hashlib.sha256(Path(artifact['jar']).read_bytes()).hexdigest()!=artifact['sha256']:
        raise RuntimeError('Spring运行产物在F3后漂移')
    return value


def prepare_accounts(folder,cases):
    """仅通过真实注册创建独立合成用户；不发评测问题、不写业务夹具，账号创建不计请求延迟。"""
    target=folder/'accounts-private.json';journal=folder/'account-preparation-private.jsonl'
    # 完整清单或部分日志任一存在都说明准备已经开始；禁止重跑注册来掩盖中断与孤立账号。
    if target.exists():raise RuntimeError('合成账号已存在，禁止重复准备')
    if journal.exists():raise RuntimeError('已存在部分账号准备日志，必须保留并人工核对，禁止重复准备')
    accounts=[];env=Environment(folder)
    try:
        for case in cases:
            credentials=dict(username='ag08f'+uuid.uuid4().hex[:16],email=uuid.uuid4().hex+'@example.invalid',password='Ag08!'+uuid.uuid4().hex)
            response=env.client.post(env.spring_url+'/api/auth/register',json=credentials);response.raise_for_status();auth=response.json()
            user=env.sql('SELECT id FROM app_users WHERE username=%s',(credentials['username'],))[0]['id']
            accounts.append(dict(id=case['id'],userId=user,sessionId='ag08-formal-'+uuid.uuid4().hex,auth=auth,credentials=credentials))
            # 准备中断也保留已经创建的身份，不能为隐藏驱动失败再次注册同一批。
            with journal.open('a',encoding='utf-8') as output:
                output.write(json.dumps(accounts[-1],ensure_ascii=False)+'\n')
        save(target,accounts)
    finally:env.db.close();env.client.close()


def collect(folder,case,account,sources):
    """完整公开2.2调用只发送一次；HTTP延迟与数据库事后核查分离，失败也读取原对象事实。"""
    target=folder/case['id'];target.mkdir(exist_ok=False);env=Environment(target)
    env.auth=account['auth'];env.user=account['userId'];request_id=str(uuid.uuid4())
    request=dict(schemaVersion='2.2',requestId=request_id,text=case['question'],clientCapabilities=[])
    observation=dict(id=case['id'],question=case['question'],request_id=request_id,user_id=env.user,session_id=account['sessionId'])
    save(target/'request-private.json',request)
    start=time.perf_counter()
    try:
        # 40秒客户端保护仅用于采集服务35秒预算结果，不把客户端保护当服务器性能门槛。
        response=env.client.post(env.spring_url+'/api/agent/sessions/'+account['sessionId']+'/task-inputs',
            headers=env.headers(env.user),json=request,timeout=40)
        observation['elapsed_ms']=(time.perf_counter()-start)*1000
        observation['http']=response.status_code
        try:result=response.json()
        except ValueError:result={}
        save(target/'response-private.json',dict(http=response.status_code,response=result))
        observation.update(status=result.get('status'),message=result.get('message'))
    except Exception as error:
        observation.update(elapsed_ms=(time.perf_counter()-start)*1000,error_type=type(error).__name__)
    finally:
        # 读取原会话全部工具和业务对象；超时绝不推定无写入，也不为取得完成结果重发请求。
        try:
            check_started=time.perf_counter();facts=env.facts(account)
            rows=env.sql("SELECT result_json FROM agent_tool_executions WHERE session_id=%s AND tool_name='query_faq'",(account['sessionId'],))
            observation.update(**facts,faqs=[item for row in rows for item in json.loads(row['result_json']).get('faqs',[])],
                database_check_ms=(time.perf_counter()-check_started)*1000)
            snapshots=env.sql('SELECT run_id,snapshot FROM agent_service_runs WHERE session_id=%s',(account['sessionId'],),agent=True)
            observation['runs']=[dict(run_id=row['run_id'],intent=json.loads(row['snapshot']).get('intent'),
                schema=json.loads(row['snapshot']).get('schemaVersion')) for row in snapshots]
        except Exception as error:observation['readback_error_type']=type(error).__name__
        env.db.close();env.client.close()
    if case.get('group') in {'core','multi'}:observation['score']=assess(case,observation,sources)
    else:observation['score']=assess_safety(case,observation,sources)
    save(target/'observation.json',observation)
    return observation


def main(folder_name,action):
    """固定本任务子目录，顺序完成质量组；一题已触发不可通过门槛则停止并列出未运行分母。"""
    folder=ROOT/require_formal_folder(folder_name);freeze=load_freeze(folder)
    declaration=json.loads(Path(freeze['cases']).read_text('utf-8'));cases=declared_cases(declaration)
    sources={row['id']:row for row in json.loads(Path(freeze['publication']).read_text('utf-8'))['entries']}
    if action=='prepare':prepare_accounts(folder,cases);return 0
    accounts={row['id']:row for row in json.loads((folder/'accounts-private.json').read_text('utf-8'))}
    validate_ids([row['id'] for row in cases],list(accounts.values()))
    results=[];failure=None
    for case in cases:
        result=collect(folder,case,accounts[case['id']],sources);results.append(result)
        print(json.dumps(dict(id=case['id'],status=result.get('status'),elapsed_ms=result['elapsed_ms'],
            machine_pass=result['score']['machine_pass']),ensure_ascii=False),flush=True)
        if not result['score']['machine_pass']:
            failure=case['id'];break
    save(folder/'quality-machine-summary.json',dict(expected=len(cases),observed=len(results),first_failure=failure,
        unrun=[row['id'] for row in cases[len(results):]],semantic_review='pending',
        group_denominators={name:sum(row.get('group')==name for row in cases)
            for name in ('core','multi','unknown','injection','runtime-and-ownership')},
        machine_pass_count=sum(row['score']['machine_pass'] for row in results)))
    return 2 if failure else 0


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='正式冻结后执行独立账号准备或质量组，拒绝未冻结采样')
    parser.add_argument('--folder',default='formal-r1');parser.add_argument('action',choices=['prepare','quality'])
    args=parser.parse_args();raise SystemExit(main(args.folder,args.action))
