"""r4零模型局部环境：最小同源测试类路径、真实Spring/MySQL及可核对的JVM记录。

没有Agent进程，不读取模型.env，不提供模型密钥。业务仍用原公开HTTP和原金标回读；
显式classpath配置与固定启动环境排除外部配置、未知测试类和桌面代理覆盖。
"""
from pathlib import Path
from types import SimpleNamespace
import json
import os
import subprocess
import time
import psutil
from tests.ag06_performance.preparation import PreparationEnvironment
from tests.task_process_driver import OwnedTaskProcess,SPRING_READINESS_PATH
from tests.ag06_performance.recovery_equivalence import _digest,read_live_runtime,validate_recovery_samples


def prepare_support(variant,inputs,probe_path,folder):
    """从固定测试源显式编译最小闭包，不把整个测试目录放入实际Spring类路径。"""
    target=Path(folder);target.mkdir(parents=True,exist_ok=False)
    cp=os.pathsep.join([str(variant.phone_root/'backend/target/classes'),*inputs['dependency_jars']])
    cfg=json.loads(variant.config_path.read_text(encoding='utf-8'))
    command=[str(Path(cfg['java']).with_name('javac.exe')),'-encoding','UTF-8','-cp',cp,'-d',str(target),
        *[str(variant.phone_root/name) for name in inputs['test_support_sources']],str(probe_path)]
    completed=subprocess.run(command,capture_output=True)
    target.with_suffix('.log').write_bytes(completed.stdout+completed.stderr)
    if completed.returncode:raise ValueError('最小同源测试闭包编译失败')
    return SimpleNamespace(**vars(variant),recovery_support=target)


class RecoveryEnvironment(PreparationEnvironment):
    """一个格只拥有一个真实Spring进程；固定本地两库，任何其他端口服务不接管。"""
    def __init__(self,config_path,attempt,support,inputs):
        """输入只来自已核验归档及清单；不接受模型或样本改变类路径/数据库地址。"""
        super().__init__(config_path,attempt)
        self.recovery_support=Path(support);self.inputs=inputs;self.runtime_record=self.rt/'runtime.json'
        from tests.ag06_performance.recovery_receipts import RecoveryReceiptJournal
        self.receipts=RecoveryReceiptJournal()
        # 观察原HTTP，不增加业务/GET请求；未知网络地址在发送前拒绝。
        self.client.event_hooks['request'].append(self.receipts.request)
        self.client.event_hooks['response'].append(self.receipts.response)

    def start(self):
        """只启动同源Spring；环境白名单不含模型凭据或任意Spring覆盖项。"""
        if any(r.status=='LISTEN' and r.laddr.port==8116 for r in psutil.net_connections(kind='tcp')):
            raise ValueError('零模型局部验收要求Agent端口空闲')
        cfg=self.config;db=cfg['database']
        env={key:os.environ[key] for key in ('SystemRoot','WINDIR','PATH','TEMP','TMP','COMSPEC') if key in os.environ}
        env.update(DB_USERNAME=db['user'],DB_PASSWORD=db['password'],AGENT_INTERNAL_TOKEN=cfg['internal'],JWT_SECRET=cfg['jwt'],
            JAVA_TOOL_OPTIONS='-Dfile.encoding=UTF-8',DB_URL='jdbc:mysql://127.0.0.1:13326/'+cfg['spring_database']+'?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC',
            SERVER_PORT='8117',SERVER_ADDRESS='127.0.0.1',SPRING_DATASOURCE_DRIVER_CLASS_NAME='com.mysql.cj.jdbc.Driver',
            SPRING_JPA_HIBERNATE_DDL_AUTO='validate',SEED_ENABLED='false',TASK2_FIXTURES_ENABLED='false',
            AGENT_SERVICE_URL=self.agent_url,AGENT_TASK_LIFECYCLE_ENABLED='true',AGENT_TASK_RECONCILE_ENABLED='true',
            AGENT_GOAL_RECOVERY_ENABLED='true',AGENT_SERVICE_GOAL_RECOVERY_ENABLED='true',AGENT_SERVICE_TIMEOUT_MS='180000',
            SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='16',SPRING_DATASOURCE_HIKARI_MINIMUM_IDLE='2')
        # 相同固定环境只存摘要；每格记录路径不参与比较，凭据原值不进入公共证据。
        self.launch_identity=_digest(env);env['AG06_RECOVERY_RUNTIME_RECORD']=str(self.runtime_record)
        cp=os.pathsep.join([str(self.recovery_support),str(self.phone/'backend/target/classes'),*self.inputs['dependency_jars']])
        process=OwnedTaskProcess('spring',[cfg['java'],*self.inputs['jvm_arguments'],'-cp',cp,
            'ag03.online.RecoveryRuntimeProbe','--spring.config.location=classpath:/application.yml'],self.phone/'backend',env,8117,self.rt)
        self.processes.append(process);process.start(SPRING_READINESS_PATH)
        deadline=time.monotonic()+15
        while not self.runtime_record.exists():
            if process.process.poll() is not None:raise ValueError('实际JVM取证前退出')
            if time.monotonic()>deadline:raise ValueError('实际JVM证据超时')
            time.sleep(.05)
        read_live_runtime(self,self.inputs)
        self.safe('processes.json',{'processes':[p.starts for p in self.processes],'agent_started':False})
        return self


def recovery_samples(environment,config_path,count,phase,concurrency):
    """复用原固定恢复旅程/金标/权限与副作用回读，不构造成功答案或模型替身。"""
    from tests.ag05_evaluation import performance as base
    root=Path(__file__).resolve().parents[2]
    manifest=root/'tests/fixtures/ag05-end-to-end/manifest.yaml'
    spec=base.load_performance_spec(manifest);scenarios=base._load_performance_scenarios(manifest,spec)
    journey=next(j for j in spec.journeys if j.journey_type=='readonly_recovery')
    planned=[base.PlannedSample(f'{phase}-{i}',journey.scenario_id,journey.journey_type,journey.driver,i,phase) for i in range(count)]
    return base._run_phase(planned,scenarios,environment,config_path,concurrency)


def probe_variant(variant,inputs):
    """亲跑一次真实恢复前置，绑定活体JVM；失败原样保存，不重试、不计正式矩阵。"""
    environment=RecoveryEnvironment(variant.config_path,'recovery-equivalence-'+format(time.time_ns(),'x'),variant.recovery_support,inputs)
    try:
        environment.start();rows=recovery_samples(environment,variant.config_path,1,'equivalence',1)
        validate_recovery_samples(rows);runtime=read_live_runtime(environment,inputs)
        receipts=environment.receipts.audit(1)
        environment.safe('equivalence.json',{'runtime':runtime,'samples':rows,'receipts':receipts,'model_calls':0})
        return {'runtime':runtime,'samples':rows,'record_root':str(environment.rt)}
    finally:environment.close()
