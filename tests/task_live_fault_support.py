"""TL-08真实两库故障验收装配：独立Spring进程、双Agent控制进程及真实传输代理。

所有夹具前置由测试classpath调用产品事务建立；控制ACK、订单与完成回执均来自真实
服务/数据库。此模块不调用最终在线留出，不把控制存储测试冒称完整模型/DAG验收。
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
import sys
import time
import uuid
import httpx
import jwt
import pymysql
import yaml
from dotenv import dotenv_values
from tests.task_fault_proxy import TaskFaultProxy
from tests.task_process_driver import OwnedTaskProcess,SPRING_READINESS_PATH


class LiveFaultEnvironment:
    """整轮验收独占已登记端口/新Spring库；每例新scope，故障之间不复用未结命令。"""
    def __init__(self,config_path,attempt):
        """凭证只读取忽略配置；证据目录必须新建，禁止覆盖首次失败。"""
        self.config_path=Path(config_path).resolve();self.config=json.loads(self.config_path.read_text(encoding='utf-8'))
        self.root=Path(self.config['root']);self.phone=Path(self.config['phone']);self.rt=self.config_path.parent/attempt
        self.rt.mkdir(exist_ok=False);self.records=[];self.processes=[];self.proxies=[]
        # 历史 TL-08 使用 13326；AG04 正式性能使用本任务独立 13336，其他端口一律拒绝。
        assert self.config['database']['port'] in {13326,13336}
        # 不同验收任务使用独立 Spring 库；未配置时保持 TL-08 原库，避免影响已冻结旧驱动。
        self.spring_database=self.config.get('spring_database','fandazi_ag03_tl08_r1')
        self.spring_url='http://127.0.0.1:'+str(self.config['spring_port'])
        self.agent_urls=['http://127.0.0.1:'+str(p) for p in self.config['agent_ports']]
        self.client=httpx.Client(timeout=80,trust_env=False)

    def headers(self,user='910000'):
        """专用短期HS256只绑定当前合成账号；不输出令牌或放入进程命令行。"""
        return {'Authorization':'Bearer '+jwt.encode(dict(sub=str(user),exp=int(time.time())+60),self.config['internal'],algorithm='HS256')}

    def user_headers(self,user):
        """为公开产品 API 签发旧式短期用户 JWT；仅绑定本轮合成账号，不附加或伪造登录会话。"""
        return {'Authorization':'Bearer '+jwt.encode(dict(sub=str(user),exp=int(time.time())+60),self.config['jwt'],algorithm='HS256')}

    def start(self):
        """先代理与真实Spring，再串行启动双Agent，避免初次建表DDL并发影响测试时序。"""
        cfg=self.config;db=cfg['database']
        self.control_proxy=TaskFaultProxy(self.agent_urls[0],cfg['control_proxy_port']).start()
        self.spring_proxy=TaskFaultProxy(self.spring_url,cfg['spring_proxy_port']).start();self.proxies=[self.control_proxy,self.spring_proxy]
        # 真实慢模型沿既有本地部署配置；凭证只进入子进程环境，不复制到报告、配置快照或命令行。
        model_env={k:v for k,v in dotenv_values('D:/project/-Demo-master/.env').items() if v is not None}
        common={**os.environ,**model_env,'PYTHONUTF8':'1','DB_USERNAME':db['user'],'DB_PASSWORD':db['password'],'AGENT_INTERNAL_TOKEN':cfg['internal'],
            'JWT_SECRET':cfg['jwt'],'JAVA_TOOL_OPTIONS':'-Dfile.encoding=UTF-8','SEED_ENABLED':'false','TASK2_FIXTURES_ENABLED':'false',
            'NO_PROXY':'127.0.0.1,localhost','no_proxy':'127.0.0.1,localhost'}
        # 产品resources先于测试目录，防止测试application.yml中的H2/create-drop覆盖真实MySQL部署。
        # 性能验收会把私有配置复制到独立证据目录；classpath 来源显式固定后，不因配置文件搬迁改变候选依赖。
        classpath_file=Path(cfg.get('classpath_file') or self.config_path.parent/'spring-test-classpath.txt')
        cp=os.pathsep.join([str(self.phone/'backend/target/classes'),str(self.phone/'backend/target/test-classes'),
            classpath_file.read_text().strip()])
        spring_env={**common,'SERVER_ADDRESS':'127.0.0.1','SERVER_PORT':str(cfg['spring_port']),
            'DB_URL':'jdbc:mysql://127.0.0.1:'+str(db['port'])+'/'+self.spring_database+'?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC',
            'SPRING_DATASOURCE_DRIVER_CLASS_NAME':'com.mysql.cj.jdbc.Driver','SPRING_JPA_HIBERNATE_DDL_AUTO':'validate',
            'AGENT_SERVICE_URL':self.control_proxy.url,'AGENT_TASK_LIFECYCLE_ENABLED':'true','AGENT_TASK_RECONCILE_ENABLED':'false',
            # GR-08 显式开启目标恢复；旧 TL-08 配置缺省关闭，保持原验收输入不变。
            'AGENT_GOAL_RECOVERY_ENABLED':str(bool(cfg.get('goal_recovery_enabled',False))).lower(),
            'SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE':'8','SPRING_DATASOURCE_HIKARI_MINIMUM_IDLE':'1'}
        self.spring=OwnedTaskProcess('spring',['D:/software/AdroidStudio/jbr/bin/java.exe','-Xms96m','-Xmx384m','-cp',cp,
            'ag03.fixture.TaskFaultFixtureApplication'],self.phone/'backend',spring_env,cfg['spring_port'],self.rt)
        self.processes.append(self.spring);self.spring.start(SPRING_READINESS_PATH)
        native=self.bridge('database')
        assert native['database_name']==self.spring_database and native['database_version'].startswith('8.'),'真实故障验收必须使用已登记原生MySQL库'
        # Agent 目标开关由同一份冻结生产配置派生，只翻转 enabled；环境变量本身不能绕过配置校验。
        goal_enabled=bool(cfg.get('goal_recovery_enabled',False))
        goal_config=None
        if goal_enabled:
            from goals.settings import load_goal_settings
            value=load_goal_settings();value['goal_recovery']['enabled']=True
            goal_config=self.rt/'goal-recovery-enabled.yaml'
            goal_config.write_text(yaml.safe_dump(value,allow_unicode=True,sort_keys=False),encoding='utf-8')
        for index,port in enumerate(cfg['agent_ports']):
            # 历史配置没有显式依赖路径时保持原回退；新性能配置必须冻结两个实际目录。
            python_deps=cfg.get('python_deps') or str(self.root/'.runtime/ag03-task-lifecycle/infra/pydeps')
            context_deps=cfg.get('context_python_deps') or 'C:/Users/caid0/.codex/worktrees/context-coreference/-Demo-master/.runtime/context-coreference/python-deps'
            agent_env={**common,'SPRING_BOOT_BASE_URL':self.spring_proxy.url,
                'DB_URL':'jdbc:mysql://127.0.0.1:'+str(db['port'])+'/dianping_intent','AG03_MODEL_GATE_DIR':str(self.rt/('model-gate-agent'+str(index+1))),
                # 测试启动器原先固定 TL-08 的 13326；显式端口确保 AG04 连接自己的 13336 数据库。
                'AGENT_TEST_DB_PORT':str(db['port']),
                'PYTHONPATH':os.pathsep.join([str(self.root),python_deps,context_deps]),
                'AGENT_GOAL_RECOVERY_ENABLED':str(goal_enabled).lower(),
                'AGENT_BUILD_VERSION':cfg.get('agent_build_version','ag03-tl08-control-storage-test')}
            if goal_config is not None:agent_env['GOAL_RECOVERY_CONFIG']=str(goal_config)
            process=OwnedTaskProcess('agent'+str(index+1),[sys.executable,'-m','uvicorn','tests.task_fault_agent:create_fault_app','--factory',
                '--host','127.0.0.1','--port',str(port)],self.root,agent_env,port,self.rt)
            self.processes.append(process);process.start('/internal/v2/health')
        self.write_safe('processes.json',dict(processes=[p.starts for p in self.processes],database=native,scope='本任务8105–8109/独立Spring库/控制存储入口'))
        return self

    def bridge(self,op,case=None,**kwargs):
        """调用测试classpath夹具边界；生产Bean真实执行，不接受期待值/假ACK作为观察。"""
        body={'op':op,**kwargs}
        if case is not None:body.update({key:case[key] for key in ('userId','sessionId')})
        response=self.client.post(self.spring_url+'/internal/v2/task-admissions/tl08-fixture',json=body,headers=self.headers())
        response.raise_for_status();return response.json()

    def seed(self,kind='switch',capture_baseline=True):
        """每例创建新合成scope；通常逐例计前值，长性能准备可改为稍后批量查询。"""
        case=self.bridge('seed',kind=kind)
        # 普通故障验收保持原逐例前值；性能驱动只延后读取，不假定零值或跳过数据库核查。
        if capture_baseline:case['baseline']=self.counts(case)
        self.records.append(dict(userId=case['userId'],sessionId=case['sessionId'],conversationEpoch=case['conversationEpoch'],kind=kind))
        return case

    def prepare(self,case,action='switch',target=None):
        """按原目录版本构造明确按钮，预备返回后才允许停进程；不由模型猜目标。"""
        directory=self.bridge('directory',case)
        selected=next((t for t in [directory.get('currentTask'),*directory['pausedTasks']] if t and t['conversationTaskId']==target),None) if target else (
            directory['pausedTasks'][0] if action in {'switch','resume'} else directory['currentTask'])
        request=dict(requestId=str(uuid.uuid4()),action=action,targetTaskId=selected['conversationTaskId'],
            expectedTaskVersion=selected['taskVersion'],expectedFocusVersion=directory['focusVersion'])
        command=self.bridge('prepare',case,request=request)
        return command,request

    def claim(self,case,command):
        """返回真实Spring持久派发信封，不自行构造目标版本/检查点。"""
        return self.bridge('claim',case,commandId=command['commandId'],owner=str(uuid.uuid4()))

    def agent_call(self,case,wire,index=0):
        """一次真实控制POST，不做隐藏重试；HTTP错误直接交给测试断言。"""
        return self.client.post(self.agent_urls[index]+'/internal/v2/agent/task-controls',json=wire,headers=self.headers(case['userId']))

    def db(self,database):
        """只连接配置中已登记的本机受限合成库，禁止生产、外部端口或任意库名。"""
        assert database in {self.spring_database,'dianping_intent'}
        db=self.config['database'];return pymysql.connect(host='127.0.0.1',port=db['port'],user=db['user'],password=db['password'],
            database=database,charset='utf8mb4',autocommit=True,cursorclass=pymysql.cursors.DictCursor)

    def sql(self,query,args=(),database=None):
        """驱动只查询或调整明确故障前置；参数绑定避免把合成身份拼成SQL。"""
        # 默认查询当前任务冻结的 Spring 库；显式 Agent 查询仍只允许固定 dianping_intent。
        database=database or self.spring_database
        with self.db(database) as connection:
            with connection.cursor() as cursor:
                cursor.execute(query,args);return cursor.fetchall() if cursor.description else cursor.rowcount

    def counts(self,case):
        """按本例user/scope查业务与执行实际记录；不把工具HTTP次数当业务次数。"""
        result={}
        for table in ['group_buy_orders','refund_requests','complaint_tickets','agent_tool_executions']:
            result[table]=self.sql('SELECT COUNT(*) AS n FROM '+table+' WHERE user_id=%s',(case['userId'],))[0]['n']
        return result

    def storage(self,case,op,request,agent=0,**kwargs):
        """向独立Agent进程发送存储边界请求，claim内部再查真实Spring权威。"""
        return self.client.post(self.agent_urls[agent]+'/internal/v2/agent/tl08-storage',json=dict(op=op,request=request,**kwargs),headers=self.headers(case['userId']))

    def request(self,case,accepted=None,query=None):
        """普通轮次身份只取真实受理返回；原文/来源/trace从实际Spring持久许可读取。"""
        admission=accepted['admission'] if accepted else case['admission'];fence=admission['fence']
        response=self.client.get(self.spring_url+'/internal/v2/task-admissions/'+fence['turnId'],headers=self.headers(case['userId']),
            params=dict(userId=case['userId'],sessionId=case['sessionId'],conversationEpoch=case['conversationEpoch']))
        response.raise_for_status();authority=response.json()
        # 运行信封沿用权威受理协议；2.3目标任务不能被测试驱动静默降级成2.2。
        protocol=admission.get('protocolVersion','2.2')
        context=dict(conversationSource=authority['source'],taskAdmission=admission)
        if protocol=='2.3':
            # 目标围栏只能来自同一次 Spring 权威回读；测试不能沿 seed 投影自行拼版本，也不能
            # 省略 goalContext 后绕开 Agent 对四字段结构与值的逐项校验。
            goal=authority.get('goalContext');required={'goalRevision','planRevision','effectVersion','goalIds'}
            assert isinstance(goal,dict) and set(goal)==required,'2.3 受理缺少权威目标上下文'
            context['goalContext']=goal
        return dict(schemaVersion=protocol,userId=case['userId'],sessionId=case['sessionId'],traceId=authority['traceId'],runId=fence['runId'],
            query=query or case['query'],context=context)

    def prime_purchase(self,case):
        """只建立真实已展示且明确确认的购买停点，后续使用产品RunEngine实际建单/持久完成。"""
        request=self.request(case);request['context']['confirmationAccepted']=True
        quote=case['quote'];state=dict(runId=request['runId'],userId=case['userId'],sessionId=case['sessionId'],intentSchemaVersion='2.0',
            contextProtocolVersion='2.2',checkpointVersion=0,intent='group_buy_order',status='waiting_confirmation',phase='confirmation',
            slots=dict(dealId=quote['dealId'],quantity=2,operation='purchase'),prepared=quote,action='create_group_buy_order',summary=case['summary'],
            conversationSource=request['context']['conversationSource'],actionVersion=1,query=case['query'])
        response=self.storage(case,'prime',request,state=state);assert response.status_code==200
        return request

    def run(self,case,request,agent=0):
        """调用产品NDJSON运行入口；不替换工作流/工具，读取完整响应后由测试核对实际停点。"""
        return self.client.post(self.agent_urls[agent]+'/internal/v2/agent/runs',json=request,headers=self.headers(case['userId']))

    def write_safe(self,name,value):
        """调用方只传公开键/摘要/计数，禁止把case或完整响应写入安全文件。"""
        (self.rt/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

    def close(self):
        """先释放代理等待，再精确停止本驱动拥有的服务，保留数据库和全部历史证据。"""
        for proxy in self.proxies:proxy.close()
        for process in reversed(self.processes):process.stop()
        self.write_safe('final-processes.json',dict(processes=[p.starts for p in self.processes],cases=self.records,
            control_http=self.control_proxy.evidence if hasattr(self,'control_proxy') else [],spring_http=self.spring_proxy.evidence if hasattr(self,'spring_proxy') else []))
        self.client.close()
