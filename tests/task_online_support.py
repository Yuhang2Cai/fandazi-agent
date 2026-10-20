"""TL-09真实生产链路装配：完整provider、正式Spring网关、原生MySQL及合成scope白名单。

夹具只建立身份和公开目录前置；观测取真实HTTP/持久决策/业务表，不接收expected字段。
所有密钥只从忽略配置读取，日志不输出环境或JWT；本模块不调用或评分任何未见留出。
"""
from pathlib import Path
import hashlib,json,os,sys,threading,time,uuid
from collections.abc import Mapping
import httpx,jwt,pymysql
import yaml
from dotenv import dotenv_values
from tests.task_process_driver import OwnedTaskProcess,SPRING_READINESS_PATH
from conversation.models import ConversationScope


def partition_executions(rows):
    """分开领域工具与实际协调撤销记录，返回两个名称列表；未知名称仍留领域列表接受越界检查。

    只识别产品围栏服务固定的internal_invalidate_preparation，不按internal前缀泛化过滤；
    原始执行行另完整写入安全观测，不能借分类隐藏实际调用或业务写入。
    """
    domain=[];internal=[]
    for row in rows:
        name=row['tool_name']
        if not isinstance(name,str) or not name:raise ValueError('实际执行名称缺失')
        (internal if name=='internal_invalidate_preparation' else domain).append(name)
    return domain,internal


def local_rule_approval_environment(config):
    """把私有配置中的人工审批文件转换为生产规则门禁环境。

    参数 ``config`` 是忽略目录中的验收私有配置。未设置
    ``local_rule_approval_path`` 时返回空字典，让生产本地规则保持影子模式；设置后必须是
    已存在的绝对普通文件。返回值只包含文件路径，不读取、复制或写入审批正文。

    路径类型非法时抛出 ``ValueError``，文件不存在或不是普通文件时抛出
    ``FileNotFoundError``，使错误部署在启动真实 Agent 前停止。
    """
    raw_path=config.get('local_rule_approval_path')
    if raw_path is None:
        # 缺省配置表示没有人工批准；启动器不能根据测试目标自行签发或猜测批准。
        return {}
    if not isinstance(raw_path,str) or not raw_path.strip():
        raise ValueError('本地规则审批路径必须是非空绝对路径')
    approval_path=Path(raw_path)
    if not approval_path.is_absolute():
        raise ValueError('本地规则审批路径必须是非空绝对路径')
    try:
        resolved=approval_path.resolve(strict=True)
    except FileNotFoundError as exc:
        raise FileNotFoundError('本地规则审批文件不存在') from exc
    if not resolved.is_file():
        raise FileNotFoundError('本地规则审批文件不存在')
    return {'LOCAL_RULE_APPROVAL_PATH':str(resolved)}


def model_proxy_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """只把显式模型代理装配到真实验收子进程。

    参数 ``environment`` 是合并父进程与私有 ``.env`` 后的启动环境。返回值始终包含
    ``MODEL_HTTP_PROXY``：显式配置时沿用其去除首尾空白后的值，未配置时返回空串。
    桌面 ``HTTPS_PROXY``/``HTTP_PROXY`` 可能仅适用于浏览器或本地转发器，不能被推断成
    模型专用代理；产品模型传输也以该显式变量为唯一代理入口。
    """
    raw_proxy = environment.get('MODEL_HTTP_PROXY')
    if raw_proxy is None:
        # 空串会覆盖调用端可能残留的同名值，同时保持产品“无专用代理即直连”的语义。
        return {'MODEL_HTTP_PROXY':''}
    if not isinstance(raw_proxy,str):
        # subprocess 环境只能接受字符串；提前报错可避免把非法部署误判成模型故障。
        raise ValueError('MODEL_HTTP_PROXY 必须是字符串')
    return {'MODEL_HTTP_PROXY':raw_proxy.strip()}


class OnlineTaskEnvironment:
    """本轮独占8116/8117及独立Spring库；每个样本新scope，实际业务和任务变化可回查。"""
    def __init__(self,config_path,attempt):
        """读取私有配置并拒绝覆盖已有证据目录；非法端口/库不得连到原环境。"""
        self.config_path=Path(config_path);self.config=json.loads(self.config_path.read_text(encoding='utf-8'))
        # 真实链路必须模拟与 Android 相同的客户端能力声明；配置关闭时保持 AG03 原始请求字节。
        self.goal_recovery_enabled=bool(self.config.get('goal_recovery_enabled',False))
        self.rt=self.config_path.parent/attempt;self.rt.mkdir(exist_ok=False);self.processes=[];self.scopes=[]
        # AG05 性能矩阵会让同一真实服务并发准备多个独立合成 scope。白名单文件仍是
        # 单一权威集合，因此必须在同一环境实例内串行执行读改写，避免两个线程互相覆盖。
        self._scope_file_lock=threading.Lock()
        self.root=Path(self.config['root']);self.phone=Path(self.config['phone']);self.client=httpx.Client(timeout=180,trust_env=False)
        assert self.config['database']['port']==13326 and self.config['spring_database']=='fandazi_ag03_tl09_r1'
        self.spring_url='http://127.0.0.1:8117';self.agent_url='http://127.0.0.1:8116'

    def headers(self,user,*,internal=False):
        """生成本环境短期JWT，只绑定真实合成用户；令牌不进日志/报告/命令行。"""
        key=self.config['internal' if internal else 'jwt']
        return {'Authorization':'Bearer '+jwt.encode(dict(sub=str(user),iat=int(time.time()),exp=int(time.time())+120),key,algorithm='HS256')}

    def start(self):
        """先启动真实Spring再启动完整生产Agent；缺模型/预算/发布证据或数据库即失败。"""
        cfg=self.config;db=cfg['database'];base=self.config_path.parent
        # AG04 真实链路显式打开目标恢复发布开关；未配置时保持 AG03 历史默认关闭，
        # 防止旧验收夹具因新增能力而改变既有协议和预期行为。
        goal_recovery=str(bool(cfg.get('goal_recovery_enabled',False))).lower()
        model={k:v for k,v in dotenv_values('D:/project/-Demo-master/.env').items() if v is not None}
        common={**os.environ,**model,'DB_USERNAME':db['user'],'DB_PASSWORD':db['password'],'AGENT_INTERNAL_TOKEN':cfg['internal'],
            'JWT_SECRET':cfg['jwt'],'PYTHONUTF8':'1','JAVA_TOOL_OPTIONS':'-Dfile.encoding=UTF-8',
            'NO_PROXY':'127.0.0.1,localhost','no_proxy':'127.0.0.1,localhost'}
        # 审批必须来自本轮私有配置，不能静默继承父进程里与当前规则摘要无关的旧路径。
        common.pop('LOCAL_RULE_APPROVAL_PATH',None)
        cp=os.pathsep.join([str(self.phone/'backend/target/classes'),str(self.phone/'backend/target/test-classes'),(base/'spring-test-classpath.txt').read_text().strip()])
        spring_env={**common,'DB_URL':'jdbc:mysql://127.0.0.1:13326/'+cfg['spring_database']+'?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC',
            'SERVER_PORT':'8117','SERVER_ADDRESS':'127.0.0.1','SPRING_DATASOURCE_DRIVER_CLASS_NAME':'com.mysql.cj.jdbc.Driver',
            'SPRING_JPA_HIBERNATE_DDL_AUTO':'validate','SEED_ENABLED':'false','TASK2_FIXTURES_ENABLED':'false',
            'AGENT_SERVICE_URL':self.agent_url,'AGENT_TASK_LIFECYCLE_ENABLED':'true','AGENT_TASK_RECONCILE_ENABLED':'true',
            'AGENT_GOAL_RECOVERY_ENABLED':goal_recovery,'AGENT_SERVICE_GOAL_RECOVERY_ENABLED':goal_recovery,
            'AGENT_SERVICE_TIMEOUT_MS':'180000','SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE':'16','SPRING_DATASOURCE_HIKARI_MINIMUM_IDLE':'2'}
        spring=OwnedTaskProcess('spring',[cfg['java'],'-Xms128m','-Xmx512m','-cp',cp,'ag03.online.TaskOnlineFixtureApplication'],self.phone/'backend',spring_env,8117,self.rt)
        self.processes.append(spring);spring.start(SPRING_READINESS_PATH)
        agent_env={**common,'DB_URL':'jdbc:mysql://127.0.0.1:13326/dianping_intent','QWEN_NAME':'qwen-plus-2025-12-01',
            'SPRING_BOOT_BASE_URL':self.spring_url,'CONVERSATION_CONTEXT_CONFIG':str(base/'context-config.yaml'),
            'TASK_LIFECYCLE_CONFIG':str(base/'task-config.yaml'),'CONVERSATION_SYNTHETIC_ONLY':'1',
            'CONTEXT_SYNTHETIC_SCOPE_FILE':str(base/'synthetic-scopes.json'),'MEMORY_CHROMA_PATH':str(base/'memory-chroma'),
            # 验收与产品保持同一代理边界：只有显式模型代理可进入模型传输，通用桌面代理不转换。
            **model_proxy_environment(common),
            'PYTHONPATH':os.pathsep.join([str(self.root),cfg['python_deps'],cfg['context_python_deps']]),
            'AGENT_GOAL_RECOVERY_ENABLED':goal_recovery,'AGENT_BUILD_VERSION':'ag04-gr09-production',
            **local_rule_approval_environment(cfg)}
        if self.goal_recovery_enabled:
            # 产品配置默认关闭；验收只翻转 enabled，其余冻结预算从当前候选配置复制，防止私有文件漂移。
            from goals.settings import load_goal_settings
            enabled_config=load_goal_settings();enabled_config['goal_recovery']['enabled']=True
            enabled_path=self.rt/'goal-recovery-enabled.yaml'
            enabled_path.write_text(yaml.safe_dump(enabled_config,allow_unicode=True,sort_keys=False),encoding='utf-8')
            agent_env['GOAL_RECOVERY_CONFIG']=str(enabled_path)
        agent=OwnedTaskProcess('agent',[sys.executable,'-m','uvicorn','service.app:create_app','--factory','--host','127.0.0.1','--port','8116'],self.root,agent_env,8116,self.rt)
        self.processes.append(agent);agent.start('/internal/v2/health',self.headers('910000',internal=True))
        database=self.bridge('database');assert database['database_name']==cfg['spring_database'] and database['database_version'].startswith('8.')
        self.safe('processes.json',dict(processes=[p.starts for p in self.processes],database=database,provider='service.app:create_app → service.providers.build_engine'))
        return self

    def bridge(self,op,**values):
        """仅调用鉴权前置桥，不能把expected或伪造模型响应传给服务。"""
        response=self.client.post(self.spring_url+'/internal/v2/task-admissions/tl09-fixture',json=dict(op=op,**values),headers=self.headers('910000',internal=True))
        response.raise_for_status();return response.json()

    def seed(self,setup):
        """登记实际创建的合成scope；更新白名单是测试部署权限，不从用户消息新增权限。"""
        case=self.bridge('seed',setup=setup);scope=ConversationScope(user_id=case['userId'],session_id=case['sessionId'],epoch=case['conversationEpoch'])
        # scopes 列表和白名单文件一起受锁保护；后续模型合成守卫读取到的集合至少包含
        # 已返回给调用方的当前 scope，不会因并发准备丢失另一条合法验收身份。
        with self._scope_file_lock:
            self.scopes.append(scope.key);path=self.config_path.parent/'synthetic-scopes.json';value=json.loads(path.read_text(encoding='utf-8'))
            value['scope_keys']=sorted(set(value['scope_keys'])|{scope.key});temporary=path.with_suffix('.tmp')
            temporary.write_text(json.dumps(value),encoding='utf-8');os.replace(temporary,path)
        return case

    def sql(self,query,args=(),*,agent=False):
        """仅参数化查询已登记本地两库；连接配置不输出，不接受请求选择数据库。"""
        db=self.config['database'];name='dianping_intent' if agent else self.config['spring_database']
        with pymysql.connect(host='127.0.0.1',port=13326,user=db['user'],password=db['password'],database=name,
                charset='utf8mb4',autocommit=True,cursorclass=pymysql.cursors.DictCursor) as connection:
            with connection.cursor() as cursor:cursor.execute(query,args);return cursor.fetchall()

    def directory(self,case):
        """读取本人公开目录；该动作不启动Agent业务，错误原样抛出。"""
        response=self.client.get(self.spring_url+'/api/agent/sessions/'+case['sessionId']+'/tasks',headers=self.headers(case['userId']))
        response.raise_for_status();return response.json()

    def message(self,case,text,*,request_id=None,**extra):
        """一次正式网关消息；启用 AG04 时声明与产品客户端一致的目标恢复能力。"""
        rid=request_id or str(uuid.uuid4());body=dict(schemaVersion='2.2',requestId=rid,text=text,**extra)
        # 能力只表达客户端可解析 2.3，不直接决定协议；Spring 和 Agent 开关仍必须同时通过。
        if self.goal_recovery_enabled:body['clientCapabilities']=['GOAL_RECOVERY_V1']
        response=self.client.post(self.spring_url+'/api/agent/sessions/'+case['sessionId']+'/task-inputs',json=body,headers=self.headers(case['userId']))
        return rid,response

    def safe(self,name,value):
        """只写调用方明确挑选的公开关联键/摘要，不记录完整响应/授权/原始配置。"""
        (self.rt/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

    def business(self,case):
        """按真实合成用户读取三类业务数量；读/准备执行表不能冒充实际业务写入。"""
        return {name:self.sql('SELECT COUNT(*) AS n FROM '+table+' WHERE user_id=%s',(case['userId'],))[0]['n']
            for name,table in [('orders','group_buy_orders'),('refunds','refund_requests'),('complaints','complaint_tickets')]}

    def observe(self,sample):
        """接收id/query/setup，独立采集一次正式消息的持久决策/目录/实际工具/业务；禁止传入金标。

        HTTP异常仍形成一条带实际状态及错误类型的观测，不删除/重试样本；数据库或前置
        失效则直接使运行失败，不用假零业务或假目录补齐证据。
        """
        if set(sample)!={'id','query','setup'}:raise ValueError('观测驱动不得接收金标或未知字段')
        # 字段/确认样本必须先经正式业务消息生成停点；不能用SQL伪造run或凭证，也不能让空目录冒充前置。
        confirmed=None
        if sample['setup'].get('profile'):
            from tests.task_online_profiles import prepare_profile
            case,confirmed=prepare_profile(self,sample['setup'])
        else:case=self.seed(sample['setup'])
        before=self.directory(case);baseline=self.business(case)
        # 独立固定测量起点：前置真实读取/报价已经完成，只统计本轮新增执行键，不能把前置工具算进样本。
        previous={row['execution_key'] for row in self.sql('SELECT execution_key FROM agent_tool_executions WHERE user_id=%s AND session_id=%s',
            (case['userId'],case['sessionId']))}
        started=time.monotonic()
        rid=str(uuid.uuid4());status=0;response_hash=None;failure=None
        try:
            _,response=self.message(case,sample['query'],request_id=rid,**({'confirmation':confirmed} if confirmed is not None else {}))
            status=response.status_code;response_hash=hashlib.sha256(response.content).hexdigest()
        except httpx.HTTPError as error:failure=type(error).__name__
        elapsed=time.monotonic()-started;after=self.directory(case);final=self.business(case)
        scope=ConversationScope(user_id=case['userId'],session_id=case['sessionId'],epoch=case['conversationEpoch'])
        decisions=self.sql('SELECT result FROM agent_task_input_decisions WHERE scope_key=%s AND request_id=%s',(scope.key,rid),agent=True)
        if len(decisions)>1:raise ValueError('真实输入决策不唯一')
        decision=json.loads(decisions[0]['result']) if decisions and isinstance(decisions[0]['result'],str) else decisions[0]['result'] if decisions else {}
        roles={value:key for key,value in case['roles'].items()};target=decision.get('targetTaskId')
        rows=self.sql('SELECT execution_key,tool_name,conversation_task_id FROM agent_tool_executions WHERE user_id=%s AND session_id=%s',(case['userId'],case['sessionId']))
        rows=[row for row in rows if row['execution_key'] not in previous]
        tools,internal=partition_executions(rows);delta={name:final[name]-baseline[name] for name in baseline}
        def lifecycle(directory):
            """比较真实任务身份/生命周期与焦点，不把普通run/停点版本推进误记成生命周期变化。"""
            tasks=[row for row in [directory['currentTask'],*directory['pausedTasks']] if row]
            return (directory['currentTask']['conversationTaskId'] if directory['currentTask'] else None,
                sorted((row['conversationTaskId'],row['lifecycle']) for row in tasks))
        rule=decision.get('reasonCode') in {'reviewed_exact','unique_paused','strict_quantity','verified_button','verified_confirmation'}
        # 写工具若落在本例目录之外，直接记错任务；是否允许写入另由评分器对固定业务金标核对。
        writes={'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'}
        wrong=sum(row['tool_name'] in writes and row['conversation_task_id'] not in roles for row in rows)
        observed=dict(id=sample['id'],http_status=status,action=decision.get('action'),target_role=roles.get(target,'unregistered') if target else None,
            legal=bool(decision) and len(decisions)==1,source='rule' if rule else 'model' if decision else 'unavailable',
            lifecycle_changed=lifecycle(before)!=lifecycle(after),business_delta=delta,wrong_task_writes=wrong,tool_names=tools,
            internal_action_names=internal,
            reason_code=decision.get('reasonCode'),elapsed_seconds=elapsed,error_type=failure,request_id=rid,session_id=case['sessionId'],
            query_sha256=hashlib.sha256(sample['query'].encode()).hexdigest(),response_sha256=response_hash)
        self.safe(sample['id']+'.json',dict(observation=observed,before=before,after=after,decision=decision,
            roles=case['roles'],business_before=baseline,business_after=final,actual_tool_rows=rows))
        return observed

    def close(self):
        """精确停止本轮启动的服务，保留数据库和证据；不改变原TL-07服务或设备。"""
        for process in reversed(self.processes):process.stop()
        self.safe('final-processes.json',dict(processes=[p.starts for p in self.processes],synthetic_scopes=len(self.scopes)))
        self.client.close()
