"""完成持久化门控：阻止检查点成功掩盖回执回滚，不调用付费模型或重放业务。"""
from copy import deepcopy
from types import SimpleNamespace
import importlib
import pytest
from conversation.models import ConversationScope
from conversation.tasks import task_key
from tests.ag06_performance import runner


def verifier():
    """先断言门控存在；旧驱动必须以指定缺失断言失败，而非导入或环境错误。"""
    assert hasattr(runner,'verify_completed_turns'),'缺少真实完成持久化门控'
    return runner.verify_completed_turns


def receipt():
    """固定合成身份与已完成回执；预期来自协议，不能从被测门控反推。"""
    scope=ConversationScope(user_id='910099',session_id='guard-session',epoch='guard-epoch')
    fence={'scope':{'userId':'910099','sessionId':'guard-session','conversationEpoch':'guard-epoch'},
        'conversationTaskId':'guard-task','runId':'guard-run','turnId':'guard-turn'}
    return {'scope_key':scope.key,'scope':scope.model_dump(),'task_key':task_key(scope,'guard-task'),
        'receipt_task_key':task_key(scope,'guard-task'),
        'task_id':'guard-task','run_id':'guard-run','turn_id':'guard-turn','state':'completed',
        'active_task_key':None,'submitted':1,'fence':fence,'user_id':'910099','session_id':'guard-session',
        'completion':{'turnId':'guard-turn','fence':deepcopy(fence),'result':{'runId':'guard-run'}}}


def environment(rows):
    """替换唯一外部数据库边界；断言针对真实门控输出，不把替身计数当业务成功。"""
    return SimpleNamespace(scopes=[receipt()['scope_key']],sql=lambda *args,**kwargs:deepcopy(rows))


@pytest.mark.parametrize('change,code',[
    ({'state':'running','completion':None,'submitted':0,'active_task_key':'occupied'},'turn_not_completed'),
    ({'turn_id':None,'state':None,'completion':None},'turn_receipt_missing'),
    ({'completion':None},'completion_missing_or_mismatched'),
    ({'submitted':0},'completion_not_submitted'),
    ({'active_task_key':'occupied'},'active_claim_not_released'),
    ({'user_id':'another-user'},'completion_owner_mismatch'),
    ({'scope_key':'b'*64},'completion_owner_mismatch'),
    ({'receipt_task_key':'wrong-task-key'},'completion_owner_mismatch'),
    ({'state':'fenced','completion':None},'turn_not_completed'),
])
def test_incomplete_or_wrong_owner_cannot_pass(change,code):
    """每项破坏一种真实持久化或归属条件，HTTP成功与检查点终态不能覆盖缺口。"""
    row={**receipt(),**change}
    result=verifier()(environment([row]))
    assert result['status']=='failed'
    assert code in {failure['code'] for failure in result['failures']}
    assert '910099' not in str(result) and 'guard-session' not in str(result)


def test_complete_receipt_and_no_task_are_distinct_valid_shapes():
    """正常已提交回执与纯问候无run分别有效，不强迫no_task创建假回执。"""
    assert verifier()(environment([receipt()]))['status']=='passed'
    empty=verifier()(environment([]))
    assert empty['status']=='passed' and empty['runs_checked']==0


def test_wrong_completion_and_duplicate_run_are_rejected():
    """结果属于别的run或同turn重复回执须阻断，不能仅检查有一行completed。"""
    row=receipt();row['completion']['result']['runId']='another-run'
    assert verifier()(environment([row]))['status']=='failed'
    result=verifier()(environment([receipt(),receipt()]))
    assert 'turn_receipt_not_unique' in {failure['code'] for failure in result['failures']}


def test_same_run_can_have_distinct_completed_turns():
    """同一run的补字段/确认可有多轮；唯一性必须按turn，不能误判正常多轮。"""
    first=receipt();second=deepcopy(first)
    second['turn_id']='guard-followup'
    second['fence']['turnId']='guard-followup'
    second['completion']['turnId']='guard-followup'
    second['completion']['fence']['turnId']='guard-followup'
    result=verifier()(environment([first,second]))
    assert result['status']=='passed','同run不同turn的合法持久回执不能被当成重复'
    assert result['runs_checked']==1 and result['turns_checked']==2


def test_database_error_is_not_replaced_by_empty_success():
    """真实查询不可用时记录安全错误类型，不能用空列表或异常正文伪造通过。"""
    def unavailable(*args,**kwargs):
        """模拟外部数据库故障正文，公开结果不得包含该正文。"""
        raise RuntimeError('private-database-error')
    env=environment([]);env.sql=unavailable
    result=verifier()(env)
    assert result['status']=='failed' and result['failures'][0]['code']=='completion_read_unavailable'
    assert 'private-database-error' not in str(result)


def test_failed_warmup_receipt_prevents_paid_formal_phase(tmp_path,monkeypatch):
    """旧评分器认为预热通过时，真实回执仍running必须阻止后续正式请求。"""
    backend=importlib.import_module('tests.ag05_evaluation.live_backend')
    traces=importlib.import_module('tests.ag06_performance.trace_artifacts')
    row=receipt();row.update(state='running',completion=None,submitted=0,active_task_key=row['task_key'])
    env=environment([row]);env.rt=tmp_path;env.processes=[]
    class Owner:
        """替换网络服务边界，测试门控顺序时不启动模型、HTTP或业务。"""
        def __init__(self,*args,**kwargs):self.environment=env
        def start(self):pass
        def close(self):pass
    class Monitor:
        """资源监测替身不产生性能证据。"""
        def __init__(self,*args):pass
        def start(self):pass
        def stop(self):return []
    called=[]
    def phase(planned,*args):
        """记录实际执行阶段，返回旧评分器的成功形状以重现漏检条件。"""
        called.append(planned)
        return [{'sample_id':'already-returned','verification':{'status':'passed'}}]
    monkeypatch.setattr(backend,'ProductionLiveBackend',Owner)
    monkeypatch.setattr(runner,'ResourceMonitor',Monitor)
    monkeypatch.setattr(runner.base,'_run_phase',phase)
    monkeypatch.setattr(runner.base,'_sample_failed',lambda row:False)
    monkeypatch.setattr(traces,'collect_trace_summary',lambda *a,**k:{'records':1,'invalid_records':0,'stage_metrics':{'spring.complete':{'count':1}}})
    cell=SimpleNamespace(variant='control',concurrency=5,batch=2,warmups=['warmup'],samples=['paid-formal'])
    result=runner.run_matrix_cell(cell,SimpleNamespace(config_path=tmp_path/'private.json'),{},tmp_path/'result.json','condition',{})
    assert result['samples']==[],'完成事务失败的预热不得继续消耗正式模型样本'
    assert called==[['warmup']]
    assert result['measurement_failure']=='turn_completion_invalid'


def test_failed_formal_receipt_is_saved_as_cell_failure(tmp_path,monkeypatch):
    """正式阶段完成回执失败不能只存诊断后继续下一格；原样本必须保留。"""
    verifier()
    # 顺序门控集成由真实run_matrix_cell执行，数据库证据按阶段返回两种形态。
    from tests.ag05_evaluation import live_backend
    from tests.ag06_performance import trace_artifacts
    env=environment([receipt()]);env.rt=tmp_path;env.processes=[]
    class Owner:
        """不启动外部进程，数据库条件与阶段返回由测试固定。"""
        def __init__(self,*args,**kwargs):self.environment=env
        def start(self):pass
        def close(self):pass
    class Monitor:
        """只提供驱动要求的资源边界。"""
        def __init__(self,*args):pass
        def start(self):pass
        def stop(self):return []
    def phase(planned,*args):
        """正式阶段返回样本后，模拟持久化完成仍缺失。"""
        if planned==['formal']:
            row=receipt();row.update(state='running',completion=None)
            env.sql=lambda *a,**k:[row]
        return [{'sample_id':planned[0]}]
    monkeypatch.setattr(live_backend,'ProductionLiveBackend',Owner)
    monkeypatch.setattr(runner,'ResourceMonitor',Monitor)
    monkeypatch.setattr(runner.base,'_run_phase',phase)
    monkeypatch.setattr(runner.base,'_sample_failed',lambda row:False)
    monkeypatch.setattr(trace_artifacts,'collect_trace_summary',lambda *a,**k:{'records':1,'invalid_records':0,'stage_metrics':{'spring.complete':{'count':1}}})
    cell=SimpleNamespace(variant='candidate',concurrency=1,batch=1,warmups=['warmup'],samples=['formal'])
    result=runner.run_matrix_cell(cell,SimpleNamespace(config_path=tmp_path/'private.json'),{},tmp_path/'result.json','condition',{})
    assert result['samples']==[{'sample_id':'formal'}]
    assert result['measurement_failure']=='turn_completion_invalid'
    assert result['completion_verification']['samples']['status']=='failed'
