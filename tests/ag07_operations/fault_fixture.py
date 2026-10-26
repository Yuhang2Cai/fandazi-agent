"""AG07零模型故障验收装配：真实MySQL仓储/任务权威/资源owner，准备操作只执行一次。

仅允许隔离源码中的测试启动；不读取开发.env，不加载生产模型，不能用此装配代替08真实模型/UI。
"""
import os
import re
from pathlib import Path


def validate_environment(env):
    """连接前固定源/恢复数据库及回环Spring；秘密只返回内存，调用方不得输出配置。"""
    try:
        port=int(env['AG07_DB_PORT']);name=env['AG07_DB_NAME']
        if (env['AG07_FIXTURE_MODE']!='ag07-07-zero-model'
                or env['SPRING_BOOT_BASE_URL']!='http://127.0.0.1:18073'
                or env['AG07_ALLOW_FIXTURE_WRITES'] not in ('0','1')
                or not env['DB_USERNAME'] or not env['DB_PASSWORD']
                or len(env['AGENT_INTERNAL_TOKEN'].encode('utf-8'))<32):
            raise ValueError('invalid_fault_fixture_environment')
        # 恢复只能接新实例、新库且只读准备模式；源与目标端口不能互换。
        if not (port==13371 and name=='dianping_intent' or port==13373
                and re.fullmatch('ag07_restore_[a-z0-9_]{1,40}',name)
                and env['AG07_ALLOW_FIXTURE_WRITES']=='0'):
            raise ValueError('unregistered_fault_database')
        return dict(port=port,database=name,writes=env['AG07_ALLOW_FIXTURE_WRITES']=='1',
            username=env['DB_USERNAME'],password=env['DB_PASSWORD'],secret=env['AGENT_INTERNAL_TOKEN'],
            spring=env['SPRING_BOOT_BASE_URL'])
    except (KeyError,TypeError) as error:
        raise ValueError('missing_fault_fixture_environment') from error


class FixtureGate:
    """每进程最多32操作；五种准备写各一次，后续启动由父驱动强制只读准备模式。"""
    WRITES=frozenset(('claim','save','goal_state','recovery_budget','context_seed'))
    def __init__(self,writes):
        """开关必须真实布尔值；实际业务轮次的总预算另由父FaultBudget持有。"""
        if type(writes) is not bool:raise ValueError('invalid_fixture_write_flag')
        self.writes=writes;self.used=set();self.calls=0

    def reserve(self,operation):
        """副作用之前消费，失败也不返还；只读请求同样有上限。"""
        if operation not in self.WRITES|{'load','status','context_read'}:raise ValueError('unknown_fixture_operation')
        if self.calls>=32:raise ValueError('fixture_operation_budget')
        if operation in self.WRITES and (not self.writes or operation in self.used):
            raise ValueError('fixture_write_not_allowed')
        self.calls+=1;self.used.add(operation)


class NoModels:
    """本阶段没有语义任务，意外分类必须失败，绝不返回假分类或回退到付费模型。"""
    def decide(self,*args,**kwargs):
        """任何调用均为驱动越界，抛错停止本轮。"""
        raise AssertionError('ag07_zero_model_violation')


def install_storage_route(app,store,authority,secret,gate):
    """测试专属接口先鉴权/对象一致性，再消费准备额度；所有写仍走产品CAS/真实权威。"""
    import asyncio
    from fastapi import Header,HTTPException
    from service.auth import verify
    from service.models import RunRequest
    from conversation.tasks import TaskConflict,TaskFenced,TaskFence

    @app.post('/internal/v2/agent/ag07-storage')
    async def storage(raw:dict,authorization:str|None=Header(default=None)):
        """父驱动使用冻结合成主体；不接受SQL、目标地址、工具名或任意执行代码。"""
        claims=verify(authorization,secret)
        request=RunRequest.model_validate(raw['request'])
        if claims['sub']!=request.user_id:raise HTTPException(403,'fixture_identity_mismatch')
        operation=raw['op'];fence=request.context['taskAdmission']['fence']
        # 所有请求先核围栏内部归属，不能借本人的JWT读取别人的runId。
        parsed=TaskFence.parse(fence)
        if (parsed.scope.user_id!=request.user_id or parsed.scope.session_id!=request.session_id
                or fence['runId']!=request.run_id
                or parsed.scope.epoch!=request.context['conversationSource']['conversationEpoch']):
            raise HTTPException(403,'fixture_fence_mismatch')
        try:
            gate.reserve(operation)
            if operation=='status':
                admission=getattr(app.state,'admission',None)
                return dict(pid=os.getpid(),calls=gate.calls,admission=admission.snapshot() if admission else None)
            if operation=='load':
                result=await asyncio.to_thread(store.runs.load,request.run_id)
                if result is not None and any(result.get(k)!=v for k,v in {
                        'userId':request.user_id,'sessionId':request.session_id}.items()):
                    raise HTTPException(403,'fixture_loaded_scope_mismatch')
                return result
            if operation=='claim':
                authoritative=await authority.admission(request)
                # 此夹具专门验证完整停点恢复；历史未提交时先停止，不能保存缺口后再回填来源。
                if authoritative.get('source',{}).get('historyRecorded') is not True:
                    raise ValueError('fixture_history_not_recorded')
                return await asyncio.to_thread(store.claim,request,authoritative)
            if operation=='save':
                version=await asyncio.to_thread(store.save_checkpoint,fence,raw['owner'],raw['state'])
                return dict(checkpointVersion=version)
            if operation=='goal_state':return await asyncio.to_thread(store.goal_state,fence)
            if operation in {'context_seed','context_read'}:
                # 固定原文候选只生成一次，回读必须经产品任务绑定，不能导入任意事件或跨对象投影。
                from tests.ag07_operations.fault_context import seed_context,read_context
                if operation=='context_seed':return await asyncio.to_thread(seed_context,store,parsed.scope,request)
                return await asyncio.to_thread(read_context,store,parsed.scope,request.run_id)
            if operation=='recovery_budget':
                if raw.get('keys')!=['ag07-f02-once'] or raw.get('limit')!=1:
                    raise HTTPException(422,'fixture_recovery_budget_scope')
                return await asyncio.to_thread(store.consume_recovery_budget,fence,raw['owner'],('ag07-f02-once',),1)
        except (TaskConflict,TaskFenced) as error:
            raise HTTPException(409,{'reasonCode':type(error).__name__}) from error
        except ValueError as error:
            raise HTTPException(422,'fixture_guard_rejected') from error


def create_fault_app(*,cleanup_runner=None):
    """在网络守卫内由隔离目录装配；初始化失败先回收本次创建连接，不降级SQLite。"""
    import asyncio
    config=validate_environment(os.environ)
    root=Path(__file__).resolve().parents[2]
    if (root/'.env').exists():raise ValueError('development_dotenv_forbidden')
    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL
    from service.runtime_resources import RuntimeResources
    from service.app import create_app
    from service.state import MySqlRunStore
    from conversation.store import ConversationStore
    from conversation.task_store import TaskStore
    from service.task_authority import TaskAuthorityClient
    from service.engine import RunEngine
    from service.spring_client import SpringToolClient
    from conversation.task_control import TaskRuntime
    resources=RuntimeResources(config['spring'])
    database=create_engine(URL.create('mysql+pymysql',username=config['username'],password=config['password'],
        host='127.0.0.1',port=config['port'],database=config['database'],query={'charset':'utf8mb4'}),
        pool_pre_ping=True,connect_args={'connect_timeout':3,'read_timeout':10,'write_timeout':10})
    resources.own('database',database.dispose)
    try:
        runs=MySqlRunStore(database);store=TaskStore(runs,ConversationStore(database))
        authority=TaskAuthorityClient(config['spring'],config['secret'],client=resources.authority)
        tools=SpringToolClient(config['spring'],config['secret'],client=resources.business)
        active=RunEngine(NoModels(),None,tools,runs,conversation_store=store.ledger,
            task_runtime=TaskRuntime(store,authority,enabled=True),readonly_scheduler=resources.readonly)
        active.resources=resources;active.task_controls=store
        app=create_app(engine=active,internal_secret=config['secret'])
        install_storage_route(app,store,authority,config['secret'],FixtureGate(config['writes']))
        return app
    except BaseException:
        # 守卫内不能另建Windows自唤醒连接；由主入口预先建立的同一Runner负责失败回收。
        if cleanup_runner is not None:cleanup_runner.run(resources.aclose())
        else:asyncio.run(resources.aclose())
        raise


def control_command(app,command):
    """仅私有管道允许状态及维护开关；不接受路径、shell或业务动作，旧版缺准入明确拒绝。"""
    if (not isinstance(command,dict) or set(command)!={'id','op'}
            or not isinstance(command['id'],str) or re.fullmatch('[0-9a-f]{32}',command['id']) is None
            or command['op'] not in ('status','maintenance_on','maintenance_off')):
        raise ValueError('invalid_private_control')
    admission=getattr(app.state,'admission',None)
    if command['op']!='status':
        if admission is None:raise ValueError('baseline_requires_external_ingress')
        admission.set_maintenance(command['op']=='maintenance_on')
    work=getattr(app.state,'work_lifecycle',None)
    if work is None and os.environ.get('AG07_RELEASE_KIND')!='ag06-stable':
        raise ValueError('work_lifecycle_observation_missing')
    # 原AG06产品没有新计数器，不能回填零；其停写依赖外层独占通道与真实正常进程退出。
    return dict(pid=os.getpid(),admission=admission.snapshot() if admission else {'coverage':'unsupported'},
                work=work.stats if work is not None else {'coverage':'unsupported'})


def main():
    """单个自有uvicorn进程；私有stdin的STOP/EOF触发正常lifespan关闭，不强杀工作线程。"""
    import sys
    import json
    import threading
    import uvicorn
    from tests.ag07_operations.fault_network import guarded_runner
    control_root=Path(os.environ['AG07_CONTROL_ROOT'])
    if not control_root.is_absolute() or not control_root.is_dir() or control_root.is_symlink():
        raise ValueError('private_control_root_required')
    with guarded_runner() as runner:
        app=create_fault_app(cleanup_runner=runner)
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18074,log_level='warning'))
        failures=[]
        def control():
            """最多64条有限JSON，正常STOP/EOF关闭；异常保留失败并停止服务，不转发模型。"""
            try:
                for _ in range(64):
                    line=sys.stdin.readline(65537)
                    if not line or line.strip()=='STOP':return
                    if len(line)>65536:raise ValueError('control_byte_budget')
                    command=json.loads(line)
                    result=control_command(app,command)
                    with (control_root/(command['id']+'.json')).open('xb') as output:
                        output.write(json.dumps({'status':'ok','result':result},ensure_ascii=True).encode('utf-8'))
                raise ValueError('control_command_budget')
            except BaseException as error:failures.append(type(error).__name__)
            finally:server.should_exit=True
        thread=threading.Thread(target=control,name='ag07-private-control',daemon=True);thread.start()
        runner.run(server.serve())
        if not server.started:raise RuntimeError('fault_service_not_started')
        if failures:raise RuntimeError('fault_private_control_failed')


if __name__=='__main__':main()
