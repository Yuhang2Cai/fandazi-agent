"""TL10真实服务与性能前置：只建立合成身份/无授权停点，不替换生产处理器。

使用正式service.app:create_app和Spring生产Bean，测试classpath仅提供目录种子桥；
共同能力前缀必须真实请求建立后克隆，目录控制明确不代表在途业务停机负载。
"""
from pathlib import Path
import copy,hashlib,json,os,sys,threading,time,uuid
import httpx,jwt,pymysql
from dotenv import dotenv_values
from sqlalchemy import create_engine,URL,MetaData,Table,select,insert
from tests.task_online_support import OnlineTaskEnvironment,model_proxy_environment
from tests.task_process_driver import OwnedTaskProcess,SPRING_READINESS_PATH


class TaskPerformanceEnvironment(OnlineTaskEnvironment):
    """独占8116/8117和TL10专用Spring库，开启/关闭采用同版本与同池/堆配置。"""
    def __init__(self,config_path,attempt,enabled):
        """只准本任务本机数据库，证据目录只能新建；enabled只来自冻结操作者参数。"""
        self.config_path=Path(config_path);self.config=json.loads(self.config_path.read_text(encoding='utf-8'))
        assert self.config['database']['port']==13326 and self.config['spring_database']=='fandazi_ag03_tl10_r1'
        assert type(enabled) is bool
        self.enabled=enabled;self.rt=self.config_path.parent/attempt;self.rt.mkdir(exist_ok=False)
        self.processes=[];self.scopes=[];self.root=Path(self.config['root']);self.phone=Path(self.config['phone'])
        # 本类为固定性能端口和专用数据库覆写了父类构造函数，因此需同步建立父类 seed
        # 依赖的白名单锁；否则并发前置会在首个合成 scope 写入前直接退出。
        self._scope_file_lock=threading.Lock()
        self.client=httpx.Client(timeout=180,trust_env=False)
        self.spring_url='http://127.0.0.1:8117';self.agent_url='http://127.0.0.1:8116'

    def bridge(self,op,**values):
        """一次调用正式前置桥；失败先保存原响应及安全摘要，再抛原HTTP异常，不重试。

        原响应只进本轮忽略目录的私有文件；公开摘要仅含操作名、状态、摘要和严格错误码，
        不输出鉴权、请求正文或任意错误描述。成功响应与原桥语义相同，不模拟产品行为。
        """
        response=self.client.post(self.spring_url+'/internal/v2/task-admissions/tl09-fixture',
            json=dict(op=op,**values),headers=self.headers('910000',internal=True))
        if response.is_error:
            # 先固定第一次失败，避免仅保留状态码导致不能区分网关、契约或参数错误。
            private=self.rt/'fixture-failure-private.json';assert not private.exists(),'禁止覆盖首次前置失败'
            private.write_bytes(response.content)
            try:code=response.json().get('code')
            except (ValueError,AttributeError):code=None
            # 自由错误描述可能包含内部细节；公开只接收短的协议错误码，其余正文保持私有。
            if not isinstance(code,str) or not code or len(code)>80 or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789' for c in code):code=None
            self.safe('fixture-failure.json',dict(operation=op,http_status=response.status_code,
                response_sha256=hashlib.sha256(response.content).hexdigest(),public_error_code=code))
        response.raise_for_status();return response.json()

    def start(self):
        """正式装配只切任务开关，固定AG02、代理、编译、连接池和MySQL持久性。"""
        cfg=self.config;db=cfg['database'];base=self.config_path.parent
        model={k:v for k,v in dotenv_values('D:/project/-Demo-master/.env').items() if v is not None}
        common={**os.environ,**model,'DB_USERNAME':db['user'],'DB_PASSWORD':db['password'],
            'AGENT_INTERNAL_TOKEN':cfg['internal'],'JWT_SECRET':cfg['jwt'],'PYTHONUTF8':'1',
            'JAVA_TOOL_OPTIONS':'-Dfile.encoding=UTF-8','NO_PROXY':'127.0.0.1,localhost','no_proxy':'127.0.0.1,localhost'}
        cp=os.pathsep.join([str(self.phone/'backend/target/classes'),str(self.phone/'backend/target/test-classes'),(base/'spring-test-classpath.txt').read_text().strip()])
        # 两条件同一产物，预热/正式组均冷启动后固定十次预热，不通过复用热进程偏袒任一条件。
        spring_env={**common,'DB_URL':'jdbc:mysql://127.0.0.1:13326/'+cfg['spring_database']+'?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC',
            'SERVER_PORT':'8117','SERVER_ADDRESS':'127.0.0.1','SPRING_DATASOURCE_DRIVER_CLASS_NAME':'com.mysql.cj.jdbc.Driver',
            'SPRING_JPA_HIBERNATE_DDL_AUTO':'validate','SEED_ENABLED':'false','TASK2_FIXTURES_ENABLED':'false',
            'AGENT_SERVICE_URL':self.agent_url,'AGENT_TASK_LIFECYCLE_ENABLED':str(self.enabled).lower(),
            'AGENT_SERVICE_PROTOCOL_VERSION':'2.1',
            'AGENT_TASK_RECONCILE_ENABLED':'true','AGENT_SERVICE_TIMEOUT_MS':'180000',
            'SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE':'32','SPRING_DATASOURCE_HIKARI_MINIMUM_IDLE':'4'}
        spring=OwnedTaskProcess('spring',[cfg['java'],'-Xms128m','-Xmx512m','-cp',cp,'ag03.online.TaskOnlineFixtureApplication'],self.phone/'backend',spring_env,8117,self.rt)
        self.processes.append(spring);spring.start(SPRING_READINESS_PATH)
        agent_env={**common,'DB_URL':'jdbc:mysql://127.0.0.1:13326/dianping_intent','QWEN_NAME':'qwen-plus-2025-12-01',
            'SPRING_BOOT_BASE_URL':self.spring_url,'CONVERSATION_CONTEXT_CONFIG':str(base/'context-config.yaml'),
            'TASK_LIFECYCLE_CONFIG':str(base/('task-on.yaml' if self.enabled else 'task-off.yaml')),
            'CONVERSATION_SYNTHETIC_ONLY':'1','CONTEXT_SYNTHETIC_SCOPE_FILE':str(base/'synthetic-scopes.json'),
            'MEMORY_CHROMA_PATH':str(base/'memory-chroma'),
            # 历史性能夹具也遵循生产传输边界，不能把桌面通用代理转换成模型专用代理。
            **model_proxy_environment(common),
            'PYTHONPATH':os.pathsep.join([str(self.root),cfg['python_deps'],cfg['context_python_deps']]),
            'AGENT_BUILD_VERSION':'ag03-tl10-fixed-performance'}
        agent=OwnedTaskProcess('agent',[sys.executable,'-m','uvicorn','service.app:create_app','--factory','--host','127.0.0.1','--port','8116'],self.root,agent_env,8116,self.rt)
        self.processes.append(agent);agent.start('/internal/v2/health',self.headers('910000',internal=True))
        database=self.bridge('database')
        assert database['database_name']==cfg['spring_database'] and database['database_version'].startswith('8.')
        durability=self.sql('SELECT @@innodb_flush_log_at_trx_commit AS flush_commit,@@sync_binlog AS sync_binlog,@@max_connections AS max_connections')[0]
        assert durability['flush_commit']==durability['sync_binlog']==1
        self.safe('processes.json',dict(processes=[p.starts for p in self.processes],database=database,durability=durability,enabled=self.enabled,
            provider='service.app:create_app → service.providers.build_engine'))
        return self

    def counts(self,owner):
        """实际领域表及工具执行表按本次合成用户统计，HTTP回复不能证明零副作用。"""
        return {name:self.sql('SELECT COUNT(*) AS n FROM '+table+' WHERE user_id=%s',(owner,))[0]['n'] for name,table in
            [('orders','group_buy_orders'),('refunds','refund_requests'),('complaints','complaint_tickets'),('tools','agent_tool_executions')]}

    def counts_many(self,owners):
        """四次参数化查询核对全部合成用户的四张真实表，返回逐用户计数，不合并掩盖增量。

        只优化验收计时之外的观察：空用户集拒绝，无匹配行显式为零；未知用户或重复聚合行拒绝。
        数据库异常原样终止，不能把读取失败补成零；不改变任何产品连接池或业务处理器。
        """
        # 输入来自本轮服务端夹具，先固定唯一顺序；参数化IN不把身份拼成SQL正文。
        owners=tuple(sorted({str(owner) for owner in owners}))
        if not owners:raise ValueError('核查用户不可为空')
        result={owner:dict(orders=0,refunds=0,complaints=0,tools=0) for owner in owners}
        marks=','.join(['%s']*len(owners))
        # 每张表完整保留逐用户结果；单次连接覆盖同批全部用户，避免110倍重复握手。
        for name,table in [('orders','group_buy_orders'),('refunds','refund_requests'),('complaints','complaint_tickets'),('tools','agent_tool_executions')]:
            rows=self.sql('SELECT user_id,COUNT(*) AS n FROM '+table+' WHERE user_id IN ('+marks+') GROUP BY user_id',owners)
            seen=set()
            for row in rows:
                owner=str(row['user_id'])
                if owner not in result or owner in seen:raise AssertionError('核查返回了非本批用户或重复用户')
                seen.add(owner);result[owner][name]=int(row['n'])
        return result

    def lock_status(self):
        """读取本机数据库全局锁等待累计值；仅作诊断，不能伪称每条请求独占锁等待。"""
        rows=self.sql("SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_row_lock_time','Innodb_row_lock_waits')")
        return {row['Variable_name']:int(row['Value']) for row in rows}

    def read_real_prefix(self,session_id):
        """读取本任务库真实合成购买停点，核对session/run/user/协议及无授权，返回原会话行和快照。

        允许复用的来源另由冻结回执证明实际HTTP/模型/历史，不能接收任意快照正文。
        身份缺失、多行、错误协议、非等待购买或旧授权均抛AssertionError，不默造待输入状态。
        数据库读取及非法JSON保持原异常，不能当作没有待确认内容。
        """
        # 只读取本机专用测试库的随机合成身份，不从聊天或生产用户取得可复制的检查点。
        rows=self.sql('SELECT s.* FROM agent_sessions s JOIN app_users u ON s.user_id=u.id WHERE s.session_id=%s AND u.username LIKE %s AND u.email LIKE %s',
            (session_id,'ag03-%','%@example.invalid'))
        assert len(rows)==1,'真实前置身份缺失或非本任务合成用户'
        original=rows[0];run=original['active_run_id']
        assert original['context_protocol_version']=='2.1' and original['active_run_status']=='waiting_input'
        snapshots=self.sql('SELECT snapshot FROM agent_service_runs WHERE run_id=%s',(run,),agent=True)
        assert len(snapshots)==1,'真实前置缺少执行停点'
        state=snapshots[0]['snapshot'];state=json.loads(state) if isinstance(state,str) else state
        # 指针与私有停点逐项匹配；存在确认或写入信息的状态不能克隆到另一会话。
        assert (state['sessionId'],str(state['userId']),state['runId'],state.get('contextProtocolVersion'))==(session_id,str(original['user_id']),run,'2.1')
        assert state['intent']=='group_buy_order' and state['status']=='waiting_input' and state['slots'].get('operation')=='purchase'
        # 原生驱动把JSON空对象返回为字符串“{}”；须按JSON语义判空，非空授权仍逐项拒绝。
        pending=original.get('pending_confirmation')
        if isinstance(pending,str):pending=json.loads(pending)
        assert not pending and not any(state.get(k) for k in ['prepared','summary','inFlightWrite','plan','action','uncertain'])
        return original,state

    def prepare_legacy(self,count):
        """实际走2.1购买待对象后克隆无授权停点及历史，准备不计时；每份独立会话/run。"""
        # 同一真实前缀可作为两条件共同固定数据，避免每组重复模型准备造成内容差异与外部等待。
        # 仅接受冻结部署给出的公开会话ID，不接受快照正文；每次复制前重新核实际持久状态。
        session_id=self.config.get('real_prefix_session_id')
        if session_id:
            original,state=self.read_real_prefix(session_id);case=dict(sessionId=session_id);owner=str(original['user_id'])
        else:
            # 尚未冻结真实来源时，由公开2.1入口首次建立；同键前置只登记身份，不生成购买结果。
            prelude='购买套餐';key=uuid.uuid4().hex
            case=self.seed(dict(legacy=True,legacyProtocol='2.1',preludeText=prelude,preludeKey=key,current=False,paused=0));owner=case['userId']
            response=self.client.post(self.spring_url+'/api/agent/sessions/'+case['sessionId']+'/messages',headers=self.headers(owner),
                json=dict(text=prelude,mode='CONFIRM',clientMessageKey=key))
            assert response.status_code==200 and response.json()['status']=='NEEDS_INPUT','旧取消须从真实购买追问建立'
            original,state=self.read_real_prefix(case['sessionId'])
        run=original['active_run_id']
        # 固定实际状态字节语义，防止原会话被后来操作改变后仍沿用旧前置回执。
        state_sha=hashlib.sha256(json.dumps(state,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if session_id:assert state_sha==self.config['real_prefix_sha256'],'真实前置状态在冻结后改变'
        # 同一真实前缀的持久消息和脱敏事件一起复制，历史读取不能用空列表冒充业务历史。
        db=self.config['database'];business=create_engine(URL.create('mysql+pymysql',username=db['user'],password=db['password'],host='127.0.0.1',port=13326,database=self.config['spring_database'],query={'charset':'utf8mb4'}))
        agent=create_engine(URL.create('mysql+pymysql',username=db['user'],password=db['password'],host='127.0.0.1',port=13326,database='dianping_intent',query={'charset':'utf8mb4'}))
        from service.state import MySqlRunStore
        store=MySqlRunStore(agent);meta=MetaData();tables={name:Table(name,meta,autoload_with=business) for name in ['agent_sessions','agent_messages','agent_events']}
        saved={}
        with business.connect() as connection:
            for name in ['agent_messages','agent_events']:
                saved[name]=[dict(r) for r in connection.execute(select(tables[name]).where(tables[name].c.session_id==case['sessionId']).order_by(tables[name].c.id)).mappings()]
        assert len(saved['agent_messages'])>=2 and saved['agent_events'],'真实前缀历史不能缺失'
        # 两条件共享同一实际原文/答复序列；只比语义正文，公开ID在克隆时必须重新生成。
        history_sha=hashlib.sha256(json.dumps([dict(role=r['role'],content=r['content']) for r in saved['agent_messages']],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if session_id:assert history_sha==self.config['real_prefix_history_sha256'],'真实前置历史在冻结后改变'
        fixtures=[]
        try:
            for _ in range(count):
                session,new_run,trace,epoch=[str(uuid.uuid4()) for _ in range(4)]
                row=copy.deepcopy(original);row.pop('id');row.update(session_id=session,active_run_id=new_run,trace_id=trace,conversation_epoch=epoch,
                    active_run_status='waiting_input',pending_confirmation=None,context_protocol_version='2.1')
                snapshot=copy.deepcopy(state);snapshot.update(runId=new_run,sessionId=session,userId=owner,traceId=trace)
                # 原2.1来源不属于新克隆会话；取消输入由Spring签发新来源，不继承原会话指代或确认元数据。
                for key in ['conversationSource','conversationTraceId','contextVersion','contextBindings','contextClarification']:snapshot.pop(key,None)
                store.save(snapshot)
                # 不携带确认/执行历史；消息公开ID和客户端键重新生成，避免跨会话展示身份冲突。
                with business.begin() as connection:
                    connection.execute(insert(tables['agent_sessions']).values(**row))
                    for name in ['agent_messages','agent_events']:
                        for original_message in saved[name]:
                            item=copy.deepcopy(original_message);item.pop('id',None);item['session_id']=session
                            if 'run_id' in item:item['run_id']=new_run
                            if 'trace_id' in item:item['trace_id']=trace
                            if 'public_id' in item:item['public_id']=str(uuid.uuid4())
                            if item.get('client_message_key'):item['client_message_key']=uuid.uuid4().hex
                            # 服务端消息防重键在全表唯一，克隆必须重新签本会话摘要，不能复用种子键。
                            if item.get('record_key'):item['record_key']=hashlib.sha256((session+':'+item['record_key']).encode()).hexdigest()
                            if 'payload' in item and item['payload'] is not None:
                                payload=json.dumps(item['payload'],ensure_ascii=False)
                                payload=payload.replace(case['sessionId'],session).replace(run,new_run)
                                item['payload']=json.loads(payload)
                            connection.execute(insert(tables[name]).values(**item))
                fixtures.append(dict(userId=owner,sessionId=session,runId=new_run,history_messages=len(saved['agent_messages']),history_events=len(saved['agent_events'])))
        finally:business.dispose();agent.dispose()
        return dict(owner=owner,fixtures=fixtures,baseline=self.counts(owner),prefix=dict(protocol='2.1',intent=state['intent'],status=state['status'],phase=state['phase'],messages=len(saved['agent_messages']),events=len(saved['agent_events']),
            source_session_id=case['sessionId'],source_run_id=run,reused_real_prefix=bool(session_id),source_snapshot_sha256=state_sha,source_history_semantic_sha256=history_sha))

    def prepare_controls(self,scenario,count):
        """仅以真实目录建立前置，正式命令和Agent ACK仍走生产HTTP；不构造假回执。"""
        fixtures=[]
        for _ in range(count):
            case=self.seed(dict(intent='deal_recommendation',current=scenario!='resume',paused=1 if scenario in {'switch','resume'} else 0))
            directory=case['directory'];target=directory['currentTask'] if scenario=='pause' else directory['pausedTasks'][0]
            request=dict(requestId=str(uuid.uuid4()),action=scenario,targetTaskId=target['conversationTaskId'],expectedTaskVersion=target['taskVersion'],expectedFocusVersion=directory['focusVersion'])
            fixtures.append(dict(userId=case['userId'],sessionId=case['sessionId'],request=request,
                target=target['conversationTaskId'],previous=directory['currentTask']['conversationTaskId'] if directory['currentTask'] else None))
        return dict(fixtures=fixtures,owners=[f['userId'] for f in fixtures],prefix=dict(activeRun=False,actual_registry=True))

    def verify_batch(self,scenario,fixtures):
        """批完成后一次读取全部实际任务/停点，再逐对象核对；不省略任何单请求正确性条件。

        校验在计时结束后；缺行/重复身份/错误焦点一律失败，不用总数量替代逐任务匹配。
        """
        if scenario=='history':return True
        # 取消检查同批全部run身份；数据库中不存在的run不能按“已取消”处理。
        if scenario=='cancel':
            runs=tuple(f['runId'] for f in fixtures)
            if not runs or len(set(runs))!=len(runs):return False
            rows=self.sql('SELECT run_id,snapshot FROM agent_service_runs WHERE run_id IN ('+','.join(['%s']*len(runs))+')',runs,agent=True)
            if len(rows)!=len(runs) or {row['run_id'] for row in rows}!=set(runs):return False
            for row in rows:
                snapshot=json.loads(row['snapshot']) if isinstance(row['snapshot'],str) else row['snapshot']
                if snapshot['status']!='cancelled':return False
            return True
        # 控制以会话分组后逐目标匹配；另一会话的正确状态不能抵消本会话错恢复。
        if scenario not in {'pause','switch','resume'}:raise ValueError('核查场景不受支持')
        sessions=tuple(f['sessionId'] for f in fixtures)
        if not sessions or len(set(sessions))!=len(sessions):return False
        rows=self.sql('SELECT session_id,conversation_task_id,lifecycle FROM agent_conversation_tasks WHERE session_id IN ('+','.join(['%s']*len(sessions))+')',sessions)
        grouped={session:{} for session in sessions}
        for row in rows:
            states=grouped.get(row['session_id'])
            if states is None or row['conversation_task_id'] in states:return False
            states[row['conversation_task_id']]=row['lifecycle']
        for fixture in fixtures:
            states=grouped[fixture['sessionId']];wanted='paused' if scenario=='pause' else 'active'
            if states.get(fixture['target'])!=wanted:return False
            active=[k for k,v in states.items() if v=='active']
            if active!=([] if scenario=='pause' else [fixture['target']]):return False
            if scenario=='switch' and states.get(fixture['previous'])!='paused':return False
        return True
