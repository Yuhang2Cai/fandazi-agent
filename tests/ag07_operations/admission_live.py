"""AG07-04一次真实双服务准入验证，输入冻结后显式执行；非性能测试、非真实模型评测。

运行时仅处理00自有双库、02既有合成执行键和本轮新问候会话。失败保留，不自动补发。
"""
from pathlib import Path
import asyncio
import concurrent.futures
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback

import httpx
import jwt
import psutil
import pymysql
import uvicorn
from dotenv import dotenv_values
from sqlalchemy import create_engine, URL, text
from tests.ag07_operations.admission_journey import AdmissionJourney, local_only, owner_count_sql
from tests.ag07_operations.admission_app import create_admission_app
from tests.ag07_operations.manifest import validate_target


def write(path, value):
    """安全摘要使用ASCII JSON；私有详细错误另外保存，不输出连接凭据。"""
    path.write_text(json.dumps(value, ensure_ascii=True, indent=2), encoding='utf-8')


def listeners(port):
    """只观察预登记端口，不结束未知进程。"""
    return {row.pid for row in psutil.net_connections(kind='tcp')
            if row.status == 'LISTEN' and row.laddr.port == port}


def docker(*args):
    """固定参数调用Docker；inspect只在内存比较必要身份字段。"""
    return subprocess.check_output(['docker', *args], timeout=40)


def main(evidence):
    """核对冻结、独占轮目录、启动与8动作、权威回读及finally清理。"""
    out = Path(evidence).resolve()
    freeze = json.loads((out/'isolated-candidate-r1.json').read_text('utf-8'))
    agent, phone = Path(freeze['agent']['source']), Path(freeze['phone']['source'])
    if Path(__file__).resolve() != agent/'tests/ag07_operations/admission_live.py':
        raise ValueError('not_frozen_source')
    if hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != freeze['driver_sha256']:
        raise ValueError('driver_changed')
    jar = phone/'backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar'
    if hashlib.sha256(jar.read_bytes()).hexdigest() != freeze['jar_sha256']:
        raise ValueError('jar_changed')
    cpfile = Path(freeze['classpath'])
    targets = json.loads((out.parent/'ag07-00/targets-declared.json').read_text('utf-8'))['targets'][:2]
    for target in targets:
        seen = json.loads(docker('inspect', target['id']))[0]
        binding = seen['HostConfig']['PortBindings']['3306/tcp'][0]
        validate_target(target, dict(owner=seen['Config']['Labels'].get('ag07.owner'),
            name=seen['Name'].lstrip('/'), id=seen['Id'], image_id=seen['Image'],
            port=int(binding['HostPort']), running=seen['State']['Running']))
        if binding['HostIp'] != '127.0.0.1':
            raise ValueError('nonprivate_target')
    if any(listeners(port) for port in (13371,13372,18073,18074)):
        raise ValueError('occupied_target')
    # 既有订单事实仅用于精确原键读取；本驱动没有seed、订单或工具写入口。
    facts = json.loads((out.parent/'ag07-02/tool-live-r1/private/facts.json').read_text('utf-8'))
    credentials = [dotenv_values(out.parent/'ag07-00/private'/f"{t['name']}.env") for t in targets]
    run = out/'admission-live-r1-preflight2'
    run.mkdir(exist_ok=False)
    private = run/'private'
    private.mkdir()
    account = os.environ['USERDOMAIN']+'\\'+os.environ['USERNAME']
    subprocess.run(['icacls',str(private),'/inheritance:r','/grant:r',account+':(OI)(CI)F',
                    'SYSTEM:(OI)(CI)F'],check=True,stdout=subprocess.DEVNULL)
    result = dict(status='preflight', model_sends=0, business_writes=0, actions=[], cleanup={})
    started=[];connections=[];db=None;spring=None;server=None;thread=None;app=None
    loop=asyncio.new_event_loop()
    pool=concurrent.futures.ThreadPoolExecutor(max_workers=2,thread_name_prefix='ag07-http')
    busy_reserved=threading.Event();receipt_reserved=threading.Event()
    gate=AdmissionJourney()
    secret=secrets.token_urlsafe(48)
    user=str(facts['scope']['userId'])
    session='ag07-admission-'+secrets.token_hex(8)

    def headers(subject=user):
        """JWT只驻内存，签名字段使用原产品协议；不保存或打印token。"""
        return {'Authorization':'Bearer '+jwt.encode({'sub':subject,'exp':int(time.time())+120},secret,algorithm='HS256')}

    def counts():
        """按原合成账号逐表回读，拒绝期间不允许任何新增持久状态。"""
        tables=('agent_sessions','agent_task_turns','agent_task_runs','confirmation_grants',
                'agent_tool_executions','group_buy_orders','refund_requests','complaint_tickets')
        with connections[1].cursor() as cursor:
            values={}
            for table in tables:
                cursor.execute(owner_count_sql(table),(user,))
                values[table]=cursor.fetchone()['n']
        return values

    def request(action, method, url, expected, **kwargs):
        """发送前扣有序额度，实际状态或Retry-After不符即停止整轮。"""
        with gate.sending(action), httpx.Client(timeout=25,trust_env=False) as client:
            # 同时建立首请求、忙请求、原键回查三个逻辑在途；只同步本驱动线程，不延迟产品。
            if action=='busy':
                busy_reserved.set()
                if not receipt_reserved.wait(3):raise TimeoutError('receipt_not_scheduled')
            if action=='receipt':receipt_reserved.set()
            response=client.request(method,url,**kwargs)
            if response.status_code!=expected:
                write(private/(action+'-failure.json'),dict(status=response.status_code,body=response.text[:6000]))
                raise AssertionError('unexpected_status_'+action)
            if expected in (429,503) and int(response.headers.get('Retry-After','0'))<1:
                raise AssertionError('missing_retry_after')
            result['actions'].append(dict(action=action,status=response.status_code,
                                           retry_after=response.headers.get('Retry-After')))
            return response

    try:
        for target, credential in zip(targets,credentials):
            docker('start',target['id']);started.append(target)
            for attempt in range(60):
                try:
                    conn=pymysql.connect(host='127.0.0.1',port=target['port'],user=credential['MYSQL_USER'],
                        password=credential['MYSQL_PASSWORD'],database=credential['MYSQL_DATABASE'],
                        autocommit=True,connect_timeout=2,cursorclass=pymysql.cursors.DictCursor)
                    connections.append(conn);break
                except pymysql.MySQLError:
                    if attempt==59:raise
                    time.sleep(1)
            with conn.cursor() as cursor:
                cursor.execute('SELECT DATABASE() AS db, @@innodb_flush_log_at_trx_commit AS durable, @@sync_binlog AS sync_binlog, @@innodb_doublewrite AS doublewrite')
                identity=cursor.fetchone()
            if (identity['db']!=credential['MYSQL_DATABASE'] or identity['durable']!=1
                    or identity['sync_binlog']!=1 or identity['doublewrite'] not in (1,'ON')):
                raise ValueError('database_durability_changed')
        with local_only():
            cred=credentials[0]
            db=create_engine(URL.create('mysql+pymysql',username=cred['MYSQL_USER'],password=cred['MYSQL_PASSWORD'],
                host='127.0.0.1',port=13371,database=cred['MYSQL_DATABASE']),pool_size=3,max_overflow=0)
            # 测试源码快照不含.env；显式注入模型替身，保持真实路由和TaskStore事务。
            os.environ.update(AG07_ADMISSION_ENABLED='true',AG07_OPERATIONS_ENABLED='true',
                AG07_OPERATIONS_ROOT=str(private/'agent-events'),AGENT_BUILD_VERSION=freeze['agent']['tree'])
            app=create_admission_app(secret,db)
            with db.connect() as connection:
                if connection.execute(text('SELECT COUNT(*) FROM agent_task_input_decisions')).scalar_one()!=0:
                    raise ValueError('agent_fixture_not_empty')
            server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18074,log_level='error',access_log=False))
            def serve():
                """单独事件循环只服务本轮Agent，结束时由主驱动join。"""
                asyncio.set_event_loop(loop);loop.run_until_complete(server.serve())
            thread=threading.Thread(target=serve,name='ag07-admission-agent');thread.start()
            for attempt in range(100):
                if server.started:break
                if not thread.is_alive():raise RuntimeError('agent_start_failed')
                time.sleep(.05)
            if not server.started:raise TimeoutError('agent_start_timeout')
            cred=credentials[1]
            env={key:os.environ[key] for key in ('SystemRoot','WINDIR','PATH','TEMP','TMP','USERPROFILE') if key in os.environ}
            env.update(SERVER_ADDRESS='127.0.0.1',SERVER_PORT='18073',AG07_FIXTURE_MODE='ag07-04-zero-model',
                DB_URL=f"jdbc:mysql://127.0.0.1:13372/{cred['MYSQL_DATABASE']}?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC",
                DB_USERNAME=cred['MYSQL_USER'],DB_PASSWORD=cred['MYSQL_PASSWORD'],JWT_SECRET=secret,AGENT_INTERNAL_TOKEN=secret,
                SPRING_DATASOURCE_DRIVER_CLASS_NAME='com.mysql.cj.jdbc.Driver',SPRING_JPA_HIBERNATE_DDL_AUTO='validate',
                AGENT_SERVICE_URL='http://127.0.0.1:18074',AGENT_TASK_LIFECYCLE_ENABLED='true',AGENT_TASK_RECONCILE_ENABLED='false',
                AGENT_GOAL_RECOVERY_ENABLED='false',SEED_ENABLED='false',TASK2_FIXTURES_ENABLED='false',
                AG07_ADMISSION_ENABLED='true',AG07_OPERATIONS_ENABLED='true',AG07_OPERATIONS_ROOT=str(private/'spring-events'),
                SPRING_BUILD_VERSION=freeze['phone']['tree'],SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='4',SPRING_DATASOURCE_HIKARI_MINIMUM_IDLE='1')
            cp=os.pathsep.join([str(phone/'backend/target/classes'),str(phone/'backend/target/test-classes'),cpfile.read_text().strip()])
            with (private/'spring.log').open('wb') as log:
                spring=subprocess.Popen(['D:/software/AdroidStudio/jbr/bin/java.exe','-Xmx384m','-Dfile.encoding=UTF-8','-cp',cp,
                    'ag07.fixture.AdmissionFixtureApplication'],cwd=phone/'backend',env=env,stdin=subprocess.PIPE,stdout=log,stderr=log,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            result['spring_pid']=spring.pid
            with httpx.Client(timeout=2,trust_env=False) as client:
                for attempt in range(30):
                    if spring.poll() is not None:raise RuntimeError('spring_start_failed')
                    try:
                        if client.get('http://127.0.0.1:18073/api/stores/cities').status_code==200:break
                    except httpx.HTTPError:pass
                    if attempt==29:raise TimeoutError('spring_start_timeout')
                    time.sleep(1)
            if listeners(18073)!={spring.pid}:raise ValueError('spring_owner_changed')
            base='http://127.0.0.1:18073'
            route=base+'/api/agent/sessions/'+session+'/task-inputs'
            raw=dict(schemaVersion='2.2',requestId='ag07-04-first',text='你好')
            initial=counts()
            held=pool.submit(request,'held','POST',route,200,json=raw,headers=headers())
            if not app.state.journey['entered'].wait(5):
                if held.done():held.result()
                raise TimeoutError('held_input_not_entered')
            before=counts()
            # 首请求已准入但未写输入回执；两个额外请求均走真实HTTP和原键数据。
            busy_route=base+'/api/agent/sessions/'+session+'-rejected/task-inputs'
            busy=pool.submit(request,'busy','POST',busy_route,503,json=raw,headers=headers())
            if not busy_reserved.wait(3):raise TimeoutError('busy_not_scheduled')
            original=facts['request'];fence=original['context']['taskAdmission']['fence']
            params=dict(userId=user,sessionId=original['sessionId'],conversationEpoch=facts['scope']['conversationEpoch'],
                conversationTaskId=fence['conversationTaskId'],runId=original['runId'],turnId=fence['turnId'])
            receipt=base+'/internal/v2/task-executions/'+facts['creation']['idempotencyKey']
            if request('receipt','GET',receipt,200,params=params,headers=headers()).json()['state']!='committed':
                raise AssertionError('original_receipt_missing')
            busy.result()
            request('foreign','POST',route,404,json=raw,headers=headers('910000'))
            internal=dict(schemaVersion='2.2',scope=dict(userId=user,sessionId=session,conversationEpoch='synthetic'),
                requestId='blocked-agent',query='你好',directory=dict(schemaVersion='2.2',focusVersion=0,throughTaskEventId=0,currentTask=None,pausedTasks=[]))
            request('agent_busy','POST','http://127.0.0.1:18074/internal/v2/agent/task-inputs/interpret',503,json=internal,headers=headers())
            after=counts()
            if after!=before:raise AssertionError('rejected_requests_changed_state')
            result['rejected_ledger_unchanged']=True
            loop.call_soon_threadsafe(app.state.journey['released'].set)
            held.result()
            request('accepted','POST',route,200,json=dict(raw,requestId='ag07-04-second'),headers=headers())
            before_rate=counts()
            request('rate','POST',route,429,json=dict(raw,requestId='ag07-04-third'),headers=headers())
            if counts()!=before_rate:raise AssertionError('rate_rejection_changed_state')
            if request('receipt_end','GET',receipt,200,params=params,headers=headers()).json()['state']!='committed':
                raise AssertionError('receipt_changed')
            final=counts()
            expected={key:0 for key in initial};expected.update(agent_sessions=1,agent_task_turns=2)
            result['ledger_delta']={key:final[key]-initial[key] for key in initial}
            if result['ledger_delta']!=expected:raise AssertionError('unexpected_persistence_delta')
            with db.connect() as connection:
                stored=connection.execute(text('SELECT COUNT(*) FROM agent_task_input_decisions')).scalar_one()
            # 本任务Agent库此前没有业务运行，初始数另须冻结为0；不同条件不拼接结果。
            if stored!=2 or app.state.journey['classified']!=2:raise AssertionError('agent_input_receipts_mismatch')
            result['agent_input_receipts']=stored
            result['admission']=app.state.admission.snapshot()
            if result['admission']['ordinary'] or result['admission']['control']:raise AssertionError('permit_leak')
            result['status']='passed_pending_archive'
    except BaseException as error:
        result['status']='failed';result['error_type']=type(error).__name__
        (private/'failure.txt').write_text(traceback.format_exc(),encoding='utf-8')
    finally:
        if app is not None:loop.call_soon_threadsafe(app.state.journey['released'].set)
        pool.shutdown(wait=True,cancel_futures=True)
        if server is not None:server.should_exit=True
        if thread is not None:
            thread.join(15);result['cleanup']['agent_thread_stopped']=not thread.is_alive()
        if not loop.is_running():loop.close()
        if spring is not None and spring.poll() is None:
            spring.stdin.write(b'STOP\n');spring.stdin.flush();spring.stdin.close()
            try:spring.wait(25)
            except subprocess.TimeoutExpired:result['cleanup']['spring_stop_timeout']=True
        if spring is not None:result['cleanup']['spring_exit']=spring.poll()
        if db is not None:db.dispose()
        for connection in connections:connection.close()
        if (spring is None or spring.poll() is not None) and (thread is None or not thread.is_alive()):
            for target in reversed(started):docker('stop','--time','20',target['id'])
            result['cleanup']['databases_stopped']=True
        result['cleanup']['ports_released']=not listeners(18073) and not listeners(18074)
        result['gate']=gate.snapshot()
        write(run/'result.json',result)
        print(json.dumps(result,ensure_ascii=True))
    return 0 if result['status']=='passed_pending_archive' and result['cleanup'].get('ports_released') else 1


if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[1]!='--execute':
        raise SystemExit('explicit_frozen_evidence_required')
    raise SystemExit(main(sys.argv[2]))
