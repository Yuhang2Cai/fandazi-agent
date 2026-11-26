"""r4等价门控反例：共同漂移、编译来源、配置与上传标记均不得豁免恢复相对项。

本组只操作临时文件；真实JVM/恢复回执另由RE-02实际运行核查，不能用本组替代。
"""
import copy
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import pytest


def api():
    """缺功能时先给指定断言失败，避免把导入/环境错误算有效红测。"""
    name='tests.ag06_performance.recovery_equivalence'
    assert importlib.util.find_spec(name) is not None,'缺少严格恢复受理等价门控'
    return importlib.import_module(name)


def sha(raw):
    """为手工金标字节固定摘要，不调用被测模块计算期望字段。"""
    return hashlib.sha256(raw).hexdigest()


def small_pair(tmp_path):
    """建立同源最小文件树，金标独立固定；仅供验证读取与拒绝行为。"""
    source={'backend/src/main/java/Admission.java':b'original-source',
        'backend/src/main/resources/application.yml':b'original-config','backend/pom.xml':b'original-pom',
        'backend/src/test/java/Fixture.java':b'original-fixture'}
    jar=tmp_path/'dependency.jar';jar.write_bytes(b'original-jar')
    jdk=tmp_path/'jdk';(jdk/'bin').mkdir(parents=True);(jdk/'bin/java.exe').write_bytes(b'original-java')
    config=tmp_path/'private.json';config.write_text(json.dumps({'java':str(jdk/'bin/java.exe'),
        'database':{'port':13326,'user':'synthetic','password':'synthetic-secret'},'spring_database':'synthetic',
        'jwt':'synthetic-jwt','internal':'synthetic-internal'}))
    expected={'baseline_source_files':{k:sha(v) for k,v in source.items()},
        'test_support_sources':['backend/src/test/java/Fixture.java'],
        'jdk_files':{'bin/java.exe':sha(b'original-java')},'dependency_jars':{str(jar):sha(b'original-jar')},
        'jvm_arguments':['-Xms128m','-Xmx512m'],'fixture':'goalSeed:goal-recovery','request_action':'retry_reads'}
    roots=[]
    for label in ('control','candidate'):
        root=tmp_path/label
        for name,raw in source.items():
            path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        classes=root/'backend/target/classes';classes.mkdir(parents=True);(classes/'Admission.class').write_bytes(b'original-bytecode')
        support=root/'runtime-support';support.mkdir();(support/'Fixture.class').write_bytes(b'original-support')
        roots.append((root,support))
    return roots,config,expected


def test_complete_actual_file_pair_can_be_compared(tmp_path):
    """完整真实读文件对可比较；若忽略资源/JAR/JDK，本组后续漂移反例会暴露缺陷。"""
    module=api();roots,config,expected=small_pair(tmp_path)
    records=[module.collect_static_inputs(root,config,expected,support) for root,support in roots]
    module.validate_static_pair(*records,expected)


@pytest.mark.parametrize('name',['backend/src/main/java/Admission.java','backend/src/main/resources/application.yml',
    'backend/pom.xml','backend/src/test/java/Fixture.java'])
def test_both_sides_changed_to_same_wrong_source_are_rejected(tmp_path,name):
    """共同漂移不能靠双方相等通过，必须分别匹配批准时固定的原字节。"""
    module=api();roots,config,expected=small_pair(tmp_path)
    for root,_ in roots:(root/name).write_bytes(b'both-changed')
    with pytest.raises(ValueError):
        records=[module.collect_static_inputs(root,config,expected,support) for root,support in roots]
        module.validate_static_pair(*records,expected)


@pytest.mark.parametrize('damage',['missing_resource','extra_source','jar','java','extra_jdk','class','support','config'])
def test_missing_or_changed_execution_input_is_rejected(tmp_path,damage):
    """遗漏或改动执行依赖、字节码和配置时必须阻塞，不只检查三份Java文件。"""
    module=api();roots,config,expected=small_pair(tmp_path)
    before=module.collect_static_inputs(*roots[0][:1],config,expected,roots[0][1])
    root,support=roots[1]
    if damage=='missing_resource':(root/'backend/src/main/resources/application.yml').unlink()
    elif damage=='extra_source':(root/'backend/src/main/java/Extra.java').write_bytes(b'extra')
    elif damage=='jar':Path(next(iter(expected['dependency_jars']))).write_bytes(b'wrong-jar')
    elif damage=='java':(Path(json.loads(config.read_text())['java'])).write_bytes(b'wrong-java')
    elif damage=='extra_jdk':(Path(json.loads(config.read_text())['java']).parent/'unexpected.dll').write_bytes(b'unknown-native-code')
    elif damage=='class':(root/'backend/target/classes/Admission.class').write_bytes(b'wrong-bytecode')
    elif damage=='support':(support/'Fixture.class').write_bytes(b'wrong-support')
    else:
        value=json.loads(config.read_text());value['jwt']='different-identity';config.write_text(json.dumps(value))
    with pytest.raises(ValueError):
        after=module.collect_static_inputs(root,config,expected,support)
        module.validate_static_pair(before,after,expected)


@pytest.mark.parametrize('forged',[True,{'status':'equivalent'},{'scope':'recovery-admission-only'},None])
def test_uploaded_flags_cannot_mint_relative_exemption(forged):
    """评分只接受当前受信驱动亲自取证的凭证，不允许样本或文件上传N/A标记。"""
    module=api()
    with pytest.raises(ValueError):module.require_recovery_proof(forged)


def test_proof_constructor_cannot_be_called_with_manual_success_flag():
    """外部调用不能用构造函数制造成功凭证，避免完整JSON复制绕过活体取证。"""
    module=api()
    with pytest.raises(ValueError):module.RecoveryProof(object(),{},{},{},{})


@pytest.mark.parametrize('damage',['pid','classpath','arguments','origin','missing_origin','database','configuration'])
def test_runtime_record_rejects_wrong_actual_origin_and_conditions(tmp_path,damage):
    """实际JVM记录换PID、类路径、来源或持久化时拒绝，不信任相等的源码摘要。"""
    from types import SimpleNamespace
    module=api()
    assert hasattr(module,'validate_runtime_record'),'缺少实际JVM来源核查'
    phone=tmp_path/'phone';support=tmp_path/'support';jar=str(tmp_path/'dependency.jar')
    environment=SimpleNamespace(phone=phone,recovery_support=support)
    inputs={'dependency_jars':{jar:'0'*64},'jvm_arguments':['-Xms128m','-Xmx512m']}
    record={'pid':17,'classpath':[str(support),str(phone/'backend/target/classes'),jar],
        'jvm_arguments':['-Dfile.encoding=UTF-8','-Xms128m','-Xmx512m'],
        'core_origins':{k:str(support if k=='launcher' else phone/'backend/target/classes')
            for k in ('launcher','controller','recovery','registry','source','repository')},
        'database':{'version':'8.0.44','catalog':'fandazi_ag03_tl09_r1','flush':1,'sync_binlog':1,'log_bin':1,'isolation':4},
        'configuration':{'pool_max':16,'pool_min':2,'goal_enabled':True,'task_enabled':True,
            'reconcile_enabled':True,'agent_url':'http://127.0.0.1:8116','handler':'com.fandazi.feature.agent.AgentGoalController#recover'}}
    original=copy.deepcopy(record)
    module.validate_runtime_record(original,environment,inputs,17)
    if damage=='pid':record['pid']=18
    elif damage=='classpath':record['classpath'].append(str(tmp_path/'unknown.jar'))
    elif damage=='arguments':record['jvm_arguments'].append('-Xint')
    elif damage=='origin':record['core_origins']['recovery']=str(tmp_path/'other')
    elif damage=='missing_origin':record['core_origins'].pop('source')
    elif damage=='database':record['database']['flush']=2
    else:record['configuration']['goal_enabled']=False
    with pytest.raises(ValueError):module.validate_runtime_record(record,environment,inputs,17)


@pytest.mark.parametrize('damage',['missing','model','tool','duplicate','business','scope'])
def test_accepted_http_is_not_enough_for_recovery_proof(damage):
    """202仍须原requestId、scope/唯一行及零副作用，错误不能以字面accepted放行。"""
    module=api();assert hasattr(module,'validate_recovery_samples'),'缺少实际回执完整核查'
    row={'model_calls':0,'tool_calls':0,'verification':{'status':'passed'},
        'journey_verification':{'status':'passed'},'observation':{'journey_evidence':{
            'recovery_rows':1,'business_delta':0,'tool_delta':0,'action':'retry_reads','state':'accepted'}}}
    module.validate_recovery_samples([copy.deepcopy(row)])
    if damage=='missing':rows=[]
    else:
        rows=[row]
        if damage=='model':row['model_calls']=1
        elif damage=='tool':row['tool_calls']=1
        elif damage=='duplicate':row['observation']['journey_evidence']['recovery_rows']=2
        elif damage=='business':row['observation']['journey_evidence']['business_delta']=1
        else:row['verification']['status']='failed'
    with pytest.raises(ValueError):module.validate_recovery_samples(rows)
