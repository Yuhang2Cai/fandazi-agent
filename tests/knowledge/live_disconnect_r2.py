"""AG08取消修复的真实依赖复验：35秒原预算内主动断连，不能靠短预算掩盖取消未传递。

只读观察器不改变生产模型及工具；逐请求保留原身份、采样和权威回读，失败不补跑。
"""
import asyncio
import hashlib
import json
import time
import uuid
from pathlib import Path

import httpx
import jwt
from conversation.models import ConversationScope
from tests.knowledge.private_mysql import ROOT
from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.live_cancellation import idle,scenario


async def disconnect(env,case,secret,kind):
    """分别在真实同步分类和响应前归属模型占用时断开，观察真正占用而非只看客户端已退出。"""
    interpretation=kind=='interpret'
    raw=dict(schemaVersion='2.0',userId=str(case['userId']),sessionId=case['sessionId'],
        traceId=str(uuid.uuid4()),runId=str(uuid.uuid4()),query='请解释团购券的退款申请条件',context={})
    if interpretation:
        raw=dict(schemaVersion='2.2',scope=dict(userId=str(case['userId']),sessionId=case['sessionId'],
            conversationEpoch=case['epoch']),requestId=str(uuid.uuid4()),query='请解释团购券的退款申请条件',
            directory=dict(schemaVersion='2.2',focusVersion=0,throughTaskEventId=0,currentTask=None,pausedTasks=[]))
    path='/internal/v2/agent/task-inputs/interpret' if interpretation else '/internal/v2/agent/runs'
    claims=dict(sub=str(case['userId']),exp=int(time.time())+90,ag08DeadlineEpochMs=int((time.time()+35)*1000))
    headers={'Authorization':'Bearer '+jwt.encode(claims,secret,algorithm='HS256')}
    observer={'Authorization':'Bearer '+jwt.encode(dict(sub=str(case['userId']),exp=int(time.time())+90),secret,algorithm='HS256')}
    samples=[];stop=asyncio.Event();busy=asyncio.Event();network={};start=time.monotonic()
    async with httpx.AsyncClient(base_url='http://127.0.0.1:19391',trust_env=False,timeout=40) as client:
        async def observe():
            """每100ms记录安全计数，模型实际进入才允许故障注入；观察自身不计未回收请求。"""
            while not stop.is_set():
                response=await client.get('/internal/v2/agent/ag08-resources',headers=observer)
                response.raise_for_status();row=response.json();samples.append(dict(seconds=time.monotonic()-start,**row))
                active=row['task_model_active'] if interpretation else row['synchronous_classifications']
                if active>0:busy.set()
                await asyncio.sleep(.1)
        async def request():
            """使用真实HTTP；取消客户端任务关闭连接，不发送取消控制或改写服务端业务状态。"""
            async with client.stream('POST',path,headers=headers,json=raw) as response:
                network['http']=response.status_code
                network['headers_seconds']=time.monotonic()-start
                await response.aread()
                network['completed_response']=True
        watcher=asyncio.create_task(observe());task=asyncio.create_task(request())
        try:
            await asyncio.wait_for(busy.wait(),8)
            network['disconnect_seconds']=time.monotonic()-start
            task.cancel();await asyncio.gather(task,return_exceptions=True)
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                if len(samples)>=3 and all(idle(row) for row in samples[-3:]):break
                await asyncio.sleep(.1)
            network['converged']=len(samples)>=3 and all(idle(row) for row in samples[-3:])
            network['convergence_after_disconnect_seconds']=time.monotonic()-start-network['disconnect_seconds']
        except Exception as error:network['error_type']=type(error).__name__
        finally:
            if not task.done():task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            stop.set();await watcher
    env.safe(kind+'-request-private.json',raw);env.safe(kind+'-samples.json',samples)
    facts=env.facts(case)
    passed=bool(busy.is_set() and network.get('converged') and not network.get('completed_response')
        and network.get('convergence_after_disconnect_seconds',99)<10 and not facts['tools'] and not any(facts['counts'].values()))
    # 归属入口必须在响应头前断开；流入口允许先发送run_started，但不能完成整条业务链。
    if interpretation:passed=passed and 'http' not in network
    env.save(kind+'-disconnect',passed,network=network,facts=facts,model_busy_observed=busy.is_set())


def main():
    """四项真实故障验证依次运行；服务版本、驱动和未放宽的10秒回收门槛事前落盘。"""
    folder=ROOT/'cancellation-live-r2';folder.mkdir(exist_ok=False);env=Environment(folder);failure=None
    try:
        env.safe('freeze.json',dict(role='开发取消修复复验，非正式质量与性能',
            scenarios=['expired','deadline','runs-disconnect','interpret-preheader-disconnect'],
            disconnect_original_budget_seconds=35,disconnect_convergence_seconds=10,
            driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            manifests={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
                ['backend-runtime-r11-manifest.json','agent-runtime-r17-manifest.json','resource-observer-r27/manifest.json']}))
        credentials=dict(username='ag08z'+uuid.uuid4().hex[:16],email=uuid.uuid4().hex+'@example.invalid',password='Ag08!'+uuid.uuid4().hex)
        response=env.client.post(env.spring_url+'/api/auth/register',json=credentials);response.raise_for_status();env.auth=response.json()
        env.safe('account-private.json',dict(credentials=credentials,auth=env.auth))
        env.user=env.sql('SELECT id FROM app_users WHERE username=%s',(credentials['username'],))[0]['id']
        cases={name:dict(userId=env.user,sessionId='ag08-cancel-'+uuid.uuid4().hex,epoch=str(uuid.uuid4()))
            for name in ('expired','deadline','runs','interpret')}
        scopes=ROOT/'goal-deployment-r1/synthetic-scopes.json';allow=json.loads(scopes.read_text('utf-8'))
        for case in cases.values():
            allow['scope_keys'].append(ConversationScope(user_id=str(env.user),session_id=case['sessionId'],epoch=case['epoch']).key)
        scopes.write_text(json.dumps(allow),'utf-8');env.safe('cases.json',cases)
        secret=json.loads((ROOT/'service-private.json').read_text('utf-8'))['AGENT_INTERNAL_TOKEN']
        for mode in ('expired','deadline'):asyncio.run(scenario(env,cases[mode],secret,mode))
        for mode in ('runs','interpret'):asyncio.run(disconnect(env,cases[mode],secret,mode))
    except Exception as error:failure=dict(type=type(error).__name__,message=str(error)[:160])
    finally:
        env.safe('summary.json',dict(passed=sum(row['passed'] for row in env.rows),steps=env.rows,failure=failure))
        env.client.close();env.db.close()
    print(json.dumps(dict(passed=sum(row['passed'] for row in env.rows),failure=failure),ensure_ascii=False))
    return 0 if failure is None else 2


if __name__=='__main__':raise SystemExit(main())
