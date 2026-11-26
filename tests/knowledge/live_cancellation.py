"""AG08 真模型截止与断连探针：私有生产装配、签名缩短期限、同步线程及协程回收实测。

不重试业务，不注入模型答案；2.0 只读 FAQ 用于覆盖仍受支持的旧客户端执行路径。
本轮是开发故障验证，15 秒收束观察窗不是正式性能门槛。首次失败保存后停止后续场景。
"""
import asyncio
import hashlib
import json
import time
import uuid

import httpx
import jwt

from tests.knowledge.private_mysql import ROOT
from tests.knowledge.live_knowledge_recovery import Environment


def idle(row):
    """同步分类、异步模型、业务 HTTP、流生产者及排队全部空闲才算真正收束。"""
    fields=('other_http_requests','stream_producers','queue_getters','synchronous_classifications',
            'task_model_active','task_model_retired_idle')
    return all(row[key]==0 for key in fields) and (row['readonly'] is None or
        row['readonly']['active']==0 and row['readonly']['waiting']==0)


async def scenario(env,case,secret,mode):
    """每次使用全新只读运行；在分类实际占用期间断开，不把未到模型的断开当模型取消。"""
    raw=dict(schemaVersion='2.0',userId=str(case['userId']),sessionId=case['sessionId'],
        traceId=str(uuid.uuid4()),runId=str(uuid.uuid4()),query='请解释团购券的退款申请条件',context={})
    # 可信测试调用方签名缩短内部截止；公开客户端不能提交或扩张这个值。
    seconds=-1 if mode=='expired' else 2 if mode=='deadline' else 5
    claims=dict(sub=raw['userId'],exp=int(time.time())+90,ag08DeadlineEpochMs=int((time.time()+seconds)*1000))
    headers={'Authorization':'Bearer '+jwt.encode(claims,secret,algorithm='HS256')}
    observer_headers={'Authorization':'Bearer '+jwt.encode(dict(sub=raw['userId'],exp=int(time.time())+90),secret,algorithm='HS256')}
    samples=[];events=[];stop=asyncio.Event();busy=asyncio.Event();network={};start=time.monotonic()
    async with httpx.AsyncClient(base_url='http://127.0.0.1:19391',trust_env=False,timeout=20) as client:
        async def observe():
            """只读计数每 100ms 记录一次；不读取原请求或改变服务控制状态。"""
            while not stop.is_set():
                response=await client.get('/internal/v2/agent/ag08-resources',headers=observer_headers)
                response.raise_for_status();row=response.json()
                samples.append(dict(seconds=round(time.monotonic()-start,4),**row))
                if row['synchronous_classifications']>0 or row['task_model_active']>0:busy.set()
                await asyncio.sleep(.1)
        watcher=asyncio.create_task(observe())
        try:
            async with client.stream('POST','/internal/v2/agent/runs',headers=headers,json=raw) as response:
                network['http']=response.status_code
                if mode=='disconnect':
                    # 不消费完终态后再假装断连；先证明模型正在占用，再关闭客户端 TCP 流。
                    await asyncio.wait_for(busy.wait(),3)
                else:
                    async for line in response.aiter_lines():
                        if line:events.append(json.loads(line))
            network['returned_seconds']=round(time.monotonic()-start,4)
            deadline=time.monotonic()+15
            # 连续三次空闲才能避免单个瞬时计数误报；保留线程池常驻，不把其总线程数当活跃工作。
            while time.monotonic()<deadline:
                if len(samples)>=3 and all(idle(row) for row in samples[-3:]):break
                await asyncio.sleep(.1)
            network['converged']=len(samples)>=3 and all(idle(row) for row in samples[-3:])
            network['converged_seconds']=round(time.monotonic()-start,4)
        except Exception as error:
            network['error_type']=type(error).__name__
        finally:
            stop.set();await watcher
    env.safe(mode+'-request-private.json',raw)
    env.safe(mode+'-samples.json',samples)
    env.safe(mode+'-events.json',events)
    facts=env.facts(case)
    rows=env.sql('SELECT run_id,session_id FROM agent_service_runs WHERE run_id=%s',(raw['runId'],),agent=True)
    success=(network.get('converged',False) and not any(facts['counts'].values()) and not facts['tools']
             and not any(item.get('eventType')=='run_completed' for item in events))
    if mode=='expired':success=success and network.get('http')==504 and not rows and not busy.is_set()
    else:success=success and busy.is_set() and network.get('returned_seconds',99)<7
    env.save(mode,success,network=network,model_busy_observed=busy.is_set(),facts=facts,run_rows=rows)


def main():
    """冻结三项开发故障场景，注册独立合成用户，最后保存结果，不自动补跑失败样本。"""
    folder=ROOT/'cancellation-live-r1';folder.mkdir(exist_ok=False)
    env=Environment(folder);failure=None
    try:
        env.safe('freeze.json',dict(role='开发真实模型故障验证，非正式性能',scenarios=['expired','deadline','disconnect'],
            deadlines_seconds=[-1,2,5],convergence_observation_seconds=15,
            expected='过期不启动；超时/断连不虚报完成；同步与异步占用实际归零；零业务写',
            manifests={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
                ['backend-runtime-r10-manifest.json','agent-runtime-r14-manifest.json','resource-observer-r1/manifest.json']},
            driver_sha256=hashlib.sha256(__import__('pathlib').Path(__file__).read_bytes()).hexdigest()))
        credentials=dict(username='ag08c'+uuid.uuid4().hex[:16],email=uuid.uuid4().hex+'@example.invalid',password='Ag08!'+uuid.uuid4().hex)
        response=env.client.post(env.spring_url+'/api/auth/register',json=credentials);response.raise_for_status();env.auth=response.json()
        env.safe('account-private.json',dict(credentials=credentials,auth=env.auth))
        env.user=env.sql('SELECT id FROM app_users WHERE username=%s',(credentials['username'],))[0]['id']
        secret=json.loads((ROOT/'service-private.json').read_text('utf-8'))['AGENT_INTERNAL_TOKEN']
        for mode in ('expired','deadline','disconnect'):
            case=dict(userId=env.user,sessionId='ag08-cancel-'+uuid.uuid4().hex)
            asyncio.run(scenario(env,case,secret,mode))
    except Exception as error:
        failure=dict(type=type(error).__name__,message=str(error)[:160])
    finally:
        env.safe('summary.json',dict(passed=sum(row['passed'] for row in env.rows),steps=env.rows,failure=failure))
        env.client.close();env.db.close()
    print(json.dumps(dict(passed=sum(row['passed'] for row in env.rows),failure=failure),ensure_ascii=False))
    return 0 if failure is None else 2


if __name__=='__main__':
    raise SystemExit(main())
