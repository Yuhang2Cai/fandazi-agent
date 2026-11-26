"""r4恢复受理等价：受信文件读取、活体JVM来源与原业务回执共同决定有限相对豁免。

本模块只服务零模型局部验收，不改变产品或原r3评分。固定源码基线防共同漂移，
当前进程持有的不可由JSON构造凭证防上传标记；任意缺证据或前后漂移均阻塞。
"""
from pathlib import Path
import hashlib
import json
import re
import copy
import psutil
from tests.ag06_performance.manifest import file_sha

_SEAL=object()
"""仅本受信进程可签发的对象身份；不序列化、不从报告或业务样本恢复。"""


def _trusted_inputs():
    """只从当前受信r4清单和完整绑定读取基线，调用者不能传另一份相等假金标。"""
    from tests.ag06_performance.manifest import load_manifest
    from tests.ag06_performance.local_r4 import load_inputs
    root=Path(__file__).resolve().parents[2]
    return load_inputs(load_manifest(root/'tests/fixtures/ag06-latency-resources/manifest-r4.yaml'),root)


def _digest(value):
    """对规范JSON固定完整身份；凭据只参与摘要，不输出原值。"""
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _files(root):
    """完整递归枚举文件，拒绝缺目录、空目录和链接逃逸，不能只抽查关键入口。"""
    root=Path(root).resolve()
    if not root.is_dir():raise ValueError('执行目录缺失')
    result={}
    for item in sorted(root.rglob('*')):
        if item.is_symlink() or not item.resolve().is_relative_to(root):raise ValueError('执行输入含链接逃逸')
        if item.is_file():result[item.relative_to(root).as_posix()]=file_sha(item)
    if not result:raise ValueError('执行目录为空')
    return result


def _stream_sha(path):
    """逐块核对完整大运行库，避免读取lib/modules时额外分配整个镜像大小的内存。"""
    value=hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda:source.read(1024*1024),b''):value.update(block)
    return value.hexdigest()


def collect_jdk_files(jdk):
    """完整纳入bin/lib/conf与release，包含本地库和安全配置；额外文件也视为漂移。"""
    jdk=Path(jdk).resolve();result={}
    for directory in ('bin','lib','conf'):
        root=jdk/directory
        if not root.exists():continue
        for item in root.rglob('*'):
            if item.is_symlink() or not item.resolve().is_relative_to(jdk):raise ValueError('JDK运行输入链接越界')
            if item.is_file():result[item.relative_to(jdk).as_posix()]=_stream_sha(item)
    if (jdk/'release').is_file():result['release']=_stream_sha(jdk/'release')
    if not result:raise ValueError('完整JDK运行输入缺失')
    return result


def collect_static_inputs(phone,config_path,inputs,support):
    """从实际隔离归档和私有配置读取全部输入；不接受上传的文件摘要替代读盘。"""
    phone=Path(phone).resolve();config=json.loads(Path(config_path).read_text(encoding='utf-8'))
    sources={'backend/src/main/'+name:sha for name,sha in _files(phone/'backend/src/main').items()}
    for name in ['backend/pom.xml',*inputs['test_support_sources']]:
        target=(phone/name).resolve()
        if not target.is_relative_to(phone) or not target.is_file():raise ValueError('固定源码缺失或越界')
        sources[name]=file_sha(target)
    # 任一侧都须匹配批准时固定的完整基线，而不只是两个实现彼此相等。
    if sources!=inputs['baseline_source_files']:raise ValueError('恢复受理完整源码偏离固定基线')
    jars={path:_stream_sha(path) for path in inputs['dependency_jars']}
    if jars!=inputs['dependency_jars']:raise ValueError('第三方JAR偏离固定基线')
    jdk=Path(config['java']).resolve().parents[1]
    java=collect_jdk_files(jdk)
    if java!=inputs['jdk_files']:raise ValueError('实际JDK偏离固定基线')
    selected={key:config[key] for key in ('java','database','spring_database','jwt','internal')}
    if 'spring_config_digest' in inputs and _digest(selected)!=inputs['spring_config_digest']:
        raise ValueError('Spring配置偏离冻结基线')
    return {'source_files':sources,'class_files':_files(phone/'backend/target/classes'),
        'support_classes':_files(support),'dependencies':jars,'jdk':java,
        'config_digest':_digest(selected),'jvm_arguments':inputs['jvm_arguments'],
        'input_identity':{key:inputs[key] for key in ('fixture','request_action')}}


def validate_static_pair(control,candidate,inputs):
    """完整字段都相同才接受；源码/JAR/JDK还须匹配独立基线，防双方共同漂移。"""
    keys={'source_files','class_files','support_classes','dependencies','jdk','config_digest','jvm_arguments','input_identity'}
    for record in (control,candidate):
        if not isinstance(record,dict) or set(record)!=keys:raise ValueError('静态证明不完整')
        if (record['source_files']!=inputs['baseline_source_files'] or record['dependencies']!=inputs['dependency_jars']
                or record['jdk']!=inputs['jdk_files'] or record['jvm_arguments']!=inputs['jvm_arguments']
                or record['input_identity']!={key:inputs[key] for key in ('fixture','request_action')}
                or not record['class_files'] or not record['support_classes']):raise ValueError('静态基线或字节码证据不完整')
    if control!=candidate:raise ValueError('双边执行输入不等价')


def require_recovery_proof(proof):
    """只允许当前活体验证器创建的有效凭证，普通JSON、空值和旧报告都不能豁免。"""
    if not isinstance(proof,RecoveryProof) or proof._seal is not _SEAL or not proof._valid:
        raise ValueError('缺少当前受信恢复受理证明')
    proof.check_static()
    return proof


class RecoveryProof:
    """当前矩阵独占的活体证明；只能由verify_recovery_equivalence完成真实前置后签发。"""
    def __init__(self,seal,variants,inputs,static,runtime):
        """保存已核对身份，任意后续漂移使凭证不可逆失效，不以重试恢复有效性。"""
        if seal is not _SEAL:raise ValueError('禁止手工构造恢复证明')
        self._seal=seal;self._valid=True;self.variants=dict(variants);self.inputs=copy.deepcopy(inputs)
        self.static=copy.deepcopy(static);self.runtime=copy.deepcopy(runtime);self.observations=[]

    def check_static(self):
        """重新读取真实文件；两边一起改成相同内容也会因原基线或初始字节码不符而失效。"""
        try:
            if not self._valid or self.inputs!=_trusted_inputs():raise ValueError('当前完整输入基线漂移或凭证已撤销')
            for name,variant in self.variants.items():
                current=collect_static_inputs(variant.phone_root,variant.config_path,self.inputs,variant.recovery_support)
                if current!=self.static[name]:raise ValueError('运行中执行输入漂移')
            validate_static_pair(self.static['control'],self.static['candidate'],self.inputs)
        except (ValueError,OSError):
            self._valid=False
            raise

    def observe(self,name,environment,samples):
        """每格在活体进程中核来源及原回执，任何模型/工具/业务错误使凭证失效。"""
        try:
            self.check_static()
            runtime=read_live_runtime(environment,self.inputs)
            if runtime!=self.runtime:raise ValueError('实际JVM或数据库身份漂移')
            validate_recovery_samples(samples)
            owned=environment.processes[0];pid=owned.process.pid
            previous=sum(r['samples'] for r in self.observations if r['pid']==pid and r['created']==owned.created)
            receipts=environment.receipts.audit(previous+len(samples))
            self.observations.append({'variant':name,'pid':pid,'created':owned.created,'samples':len(samples),'receipts':receipts})
        except (ValueError,OSError,KeyError):
            self._valid=False
            raise

    def receipt(self):
        """仅生成可审阅收据；它是证据而非可以重新上传获得豁免的许可。"""
        self.check_static()
        identity={'static':self.static['control'],'runtime':self.runtime,'inputs':self.inputs}
        return {'status':'equivalent' if self._valid else 'invalidated','scope':'recovery-admission-only',
            'relative_status':'not_applicable_unchanged_recovery_admission','identity_sha256':_digest(identity),
            'identity':identity,'observations':list(self.observations)}


def validate_recovery_samples(samples):
    """原旅程及scope核查先通过，再接受唯一原键回执；不以HTTP或自然语言成功替代。"""
    if not samples:raise ValueError('缺真实恢复回执')
    for row in samples:
        evidence=row.get('observation',{}).get('journey_evidence',{})
        if (type(row.get('model_calls')) is not int or row['model_calls']!=0
                or type(row.get('tool_calls')) is not int or row['tool_calls']!=0
                or row.get('verification',{}).get('status')!='passed'
                or row.get('journey_verification',{}).get('status')!='passed'
                or evidence.get('recovery_rows')!=1 or evidence.get('business_delta')!=0
                or evidence.get('tool_delta')!=0 or evidence.get('action')!='retry_reads'
                or evidence.get('state')!='accepted'):raise ValueError('实际恢复回执或副作用核查不符')


def validate_runtime_record(raw,environment,inputs,pid):
    """核JVM实际输出与受信启动条件；该校验本身不签发任何可用于豁免的凭证。"""
    if type(raw.get('pid')) is not int or raw['pid']!=pid:raise ValueError('JVM记录不是当前进程')
    expected=[str(environment.recovery_support.resolve()),str((environment.phone/'backend/target/classes').resolve()),
              *inputs['dependency_jars']]
    if [str(Path(p).resolve()) for p in raw['classpath']]!=expected:raise ValueError('实际类路径缺失或有未知覆盖')
    if sorted(raw['jvm_arguments'])!=sorted([*inputs['jvm_arguments'],'-Dfile.encoding=UTF-8']):
        raise ValueError('JVM实际参数漂移')
    for name,origin in raw['core_origins'].items():
        expected_root=environment.recovery_support if name=='launcher' else environment.phone/'backend/target/classes'
        if Path(origin).resolve()!=expected_root.resolve():raise ValueError('核心类实际来源不符')
    if set(raw['core_origins'])!={'launcher','controller','recovery','registry','source','repository'}:
        raise ValueError('核心类实际加载证据缺失')
    database={'version':'8.0.44','catalog':'fandazi_ag03_tl09_r1','flush':1,'sync_binlog':1,'log_bin':1,'isolation':4}
    if _digest(raw['database'])!=_digest(database):
        raise ValueError('实际数据库或持久化条件漂移')
    configuration={'pool_max':16,'pool_min':2,'goal_enabled':True,'task_enabled':True,
        'reconcile_enabled':True,'agent_url':'http://127.0.0.1:8116',
        'handler':'com.fandazi.feature.agent.AgentGoalController#recover'}
    if _digest(raw['configuration'])!=_digest(configuration):raise ValueError('实际Spring配置或处理器漂移')


def read_live_runtime(environment,inputs):
    """从本驱动拥有的真实JVM读取记录，绑定PID/创建时间/命令与实际加载核心类来源。"""
    from tests.ag06_performance.recovery_environment import RecoveryEnvironment
    if not isinstance(environment,RecoveryEnvironment) or len(environment.processes)!=1:
        raise ValueError('恢复证明不接受上传的运行时环境')
    owned=environment.processes[0];process=owned.process
    if process is None or process.poll() is not None:raise ValueError('实际JVM未存活')
    actual=psutil.Process(process.pid)
    if actual.create_time()!=owned.created or actual.cmdline()!=owned.command:raise ValueError('实际进程来源不符')
    raw=json.loads(environment.runtime_record.read_text(encoding='utf-8'))
    validate_runtime_record(raw,environment,inputs,process.pid)
    # 独立用真实数据源对应的同库读取完整列/索引结构；不读取业务正文或把缺行当空结构。
    columns=environment.sql('SELECT TABLE_NAME,COLUMN_NAME,ORDINAL_POSITION,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,EXTRA FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME,ORDINAL_POSITION')
    indexes=environment.sql('SELECT TABLE_NAME,INDEX_NAME,NON_UNIQUE,SEQ_IN_INDEX,COLUMN_NAME,SUB_PART,INDEX_TYPE FROM information_schema.statistics WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME,INDEX_NAME,SEQ_IN_INDEX')
    if not columns or not indexes:raise ValueError('实际数据库结构证据缺失')
    # 路径和PID各自核对，比较身份不把不同进程/归档误当同一个账号或对象。
    return {'java_version':raw['java_version'],'jvm_arguments':raw['jvm_arguments'],
        'configuration':raw['configuration'],'database':raw['database'],
        'schema_sha256':_digest({'columns':columns,'indexes':indexes}),'launch_environment_sha256':environment.launch_identity}


def verify_recovery_equivalence(variants,inputs,probe):
    """受信编排顺序亲跑双边真实前置；probe必须是固定本模块环境装配，不能传上传结果。"""
    from tests.ag06_performance.recovery_environment import probe_variant
    if probe is not probe_variant:raise ValueError('禁止上传或替换真实恢复探针')
    if inputs!=_trusted_inputs():raise ValueError('恢复输入不是当前受信完整基线')
    static={name:collect_static_inputs(v.phone_root,v.config_path,inputs,v.recovery_support) for name,v in variants.items()}
    validate_static_pair(static['control'],static['candidate'],inputs)
    observed={name:probe_variant(variant,inputs) for name,variant in variants.items()}
    if observed['control']['runtime']!=observed['candidate']['runtime']:raise ValueError('实际双JVM运行时不等价')
    proof=RecoveryProof(_SEAL,variants,inputs,static,observed['control']['runtime'])
    proof.check_static()
    return proof
