"""TL10性能证据组件：防止漏采样、混合分位数及错误被当作有效性能通过。"""
import copy
import json
from tests import run_task_lifecycle_performance as runner


def required(name):
    """缺少约定的评分函数直接触发稳定断言，不把导入或环境错误冒充红测。"""
    value=getattr(runner,name,None)
    assert callable(value),'性能运行器未实现'+name
    return value


def test_performance_environment_initializes_concurrent_scope_file_lock(tmp_path):
    """性能环境覆写父类构造函数后仍须初始化白名单锁，防止真实并发前置在运行期崩溃。"""
    from tests.task_control_profile_app import TaskPerformanceEnvironment
    config=tmp_path/'task-private.json'
    config.write_text(json.dumps(dict(database=dict(port=13326),spring_database='fandazi_ag03_tl10_r1',
        root=str(tmp_path),phone=str(tmp_path))),encoding='utf-8')
    environment=TaskPerformanceEnvironment(config,'attempt',False)
    # 非阻塞获取同时证明字段存在且为可用锁；立即释放，避免测试残留锁影响后续断言。
    assert environment._scope_file_lock.acquire(blocking=False)
    environment._scope_file_lock.release()


def test_manifest_has_exactly_6300_samples_and_630_warmups():
    """全部场景/条件显式列入矩阵；分母不可依赖循环碰巧执行次数。"""
    rows=required('build_manifest')([1,5,20],3,100,10)
    assert len(rows)==63
    assert sum(row['samples'] for row in rows)==6300
    assert sum(row['warmup'] for row in rows)==630
    pairs={(row['scenario'],row['enabled']) for row in rows}
    assert pairs=={('history',True),('history',False),('cancel',True),('cancel',False),('pause',True),('switch',True),('resume',True)}


def test_quantiles_keep_slow_requests_and_empty_is_unmeasured():
    """慢请求不可剔除，空观测不可补零伪装达标；采用最近秩分位。"""
    q=required('quantile')
    assert q([],0.95) is None
    assert q(list(range(1,100))+[9999],0.99)==99
    assert q(list(range(1,100))+[9999],1)==9999


def test_resource_observation_keeps_low_point_and_rejects_missing_memory():
    """末尾内存恢复不能掩盖采样中途不足；缺测、非法值不允许伪装资源稳定。"""
    summarize=required('summarize_resources');gib=1024**3
    healthy=dict(total_bytes=16*gib,available_bytes=4*gib)
    assert summarize([healthy,healthy])['sufficient'] is True
    result=summarize([healthy,dict(total_bytes=16*gib,available_bytes=gib//2),healthy])
    assert result['valid'] is True and result['sufficient'] is False and result['minimum_available_bytes']==gib//2
    for observations in [[],[{}],[dict(total_bytes=16*gib,available_bytes=float('nan'))],[dict(total_bytes=16*gib,available_bytes=17*gib)]]:
        assert summarize(observations)['valid'] is False


def test_known_partial_regression_stops_without_claiming_full_acceptance():
    """同一场景两批已退化即可停止浪费采样；不完整矩阵仍不能被判通过。"""
    detect=required('known_regressions');rows=[]
    for batch in [1,2]:
        rows.extend([dict(scenario='history',concurrency=1,batch=batch,enabled=False,elapsed_ms={'p95':10}),
                     dict(scenario='history',concurrency=1,batch=batch,enabled=True,elapsed_ms={'p95':12})])
    assert detect(rows[:2])==[]
    assert detect(rows)==[dict(scenario='history',concurrency=1,failed_batches=[1,2])]
    assert required('evaluate')(rows)['complete'] is False


def reports():
    """独立构造固定63组实际记录形状；不调用服务或测量宿主性能。"""
    return [dict(**row,elapsed_ms={'p50':5,'p95':10,'p99':12},errors=0,warmup_errors=0,business_delta=0,tool_delta=0,verified=True,
                 resource_observations=[dict(total_bytes=16*1024**3,available_bytes=4*1024**3)]) for row in required('build_manifest')([1,5,20],3,100,10)]


def test_full_score_rechecks_raw_resources_and_cannot_trust_declared_pass():
    """完整分母也不能掩盖资源缺测或中途不足；手填的充分标记不覆盖原始内存观测。"""
    rows=reports();rows[0]['resources']=dict(valid=True,sufficient=True)
    rows[0]['resource_observations'].append(dict(total_bytes=16*1024**3,available_bytes=512*1024**2))
    assert required('evaluate')(rows)['passed'] is False
    rows=reports();rows[0].pop('resource_observations')
    assert required('evaluate')(rows)['passed'] is False


def test_explicit_low_memory_waiver_keeps_observations_and_invalid_data_blocked():
    """明确忽略内存门槛时低内存仅记录；缺测、非法读数仍不能伪造完整验收证据。"""
    policy=required('resource_policy');low=[dict(total_bytes=16*1024**3,available_bytes=512*1024**2)]
    assert policy(low)['accepted'] is False
    result=policy(low,allow_low_memory=True)
    assert result['accepted'] is True and result['sufficient'] is False
    assert result['memory_requirement_waived'] is True and result['minimum_available_bytes']==512*1024**2
    for rows in [[],[{}],[dict(total_bytes=16*1024**3,available_bytes=-1)]]:
        assert policy(rows,allow_low_memory=True)['accepted'] is False


def test_low_memory_waiver_does_not_relax_performance_correctness_or_denominator():
    """用户只豁免内存限制；原两批P95、分母、真实状态和零副作用门槛均继续阻塞。"""
    import inspect
    score=required('evaluate')
    assert 'allow_low_memory' in inspect.signature(score).parameters,'评分必须显式接收内存豁免，不能静默改默认标准'
    rows=reports()
    for row in rows:row['resource_observations']=[dict(total_bytes=16*1024**3,available_bytes=512*1024**2)]
    result=score(rows,allow_low_memory=True)
    assert result['passed'] is True and result['memory_requirement_waived'] is True
    assert score(rows)['passed'] is False
    assert score(rows[:-1],allow_low_memory=True)['passed'] is False
    for name in ['errors','warmup_errors','business_delta','tool_delta']:
        broken=copy.deepcopy(rows);broken[0][name]=1
        assert score(broken,allow_low_memory=True)['passed'] is False
    broken=copy.deepcopy(rows);broken[0]['resource_observations']=[]
    assert score(broken,allow_low_memory=True)['passed'] is False
    for row in rows:
        if row['scenario']=='history' and row['enabled'] and row['concurrency']==1 and row['batch'] in [1,2]:
            row['elapsed_ms']['p95']=12
    result=score(rows,allow_low_memory=True)
    assert result['passed'] is False and result['regressions']==[dict(scenario='history',concurrency=1,failed_batches=[1,2])]


def test_regression_gate_is_per_scenario_and_concurrency_two_of_three():
    """一批退化不误阻塞，两批同场景同并发退化必须阻塞，不能合并其他场景稀释。"""
    rows=reports();score=required('evaluate')
    picked=[row for row in rows if row['scenario']=='history' and row['enabled'] and row['concurrency']==5]
    picked[0]['elapsed_ms']['p95']=11.1
    assert score(rows)['passed']
    picked[1]['elapsed_ms']['p95']=11.1
    result=score(rows)
    assert not result['passed'] and result['regressions']==[{'scenario':'history','concurrency':5,'failed_batches':[1,2]}]


def test_new_controls_have_no_invented_absolute_threshold():
    """新增能力没有旧版基线，不能拿历史只读的绝对耗时阈值误判它。"""
    rows=reports()
    for row in rows:
        if row['scenario'] in {'pause','switch','resume'}:row['elapsed_ms']['p95']=10000
    assert required('evaluate')(rows)['passed']


def test_missing_samples_errors_or_business_changes_block():
    """未完整采样、预热错误与实际写入都阻塞；不能只留下成功请求。"""
    score=required('evaluate');base=reports()
    assert not score(base[:-1])['passed']
    for key in ['errors','warmup_errors','business_delta','tool_delta']:
        rows=copy.deepcopy(base);rows[0][key]=1
        assert not score(rows)['passed'],key
    rows=copy.deepcopy(base);rows[0]['samples']=99
    assert not score(rows)['passed']
    # 不同用户的一增一减不能借总和为零通过同一个“零副作用”门槛。
    rows=copy.deepcopy(base);rows[0]['side_effect_deltas']=[dict(user_id='17',table='orders',delta=1),dict(user_id='18',table='orders',delta=-1)]
    assert not score(rows)['passed'],'逐用户非零变化不得被总和抵消'


def test_batch_counts_preserve_every_owner_and_zero_missing():
    """核查每个用户每张表但只建立四次连接；无业务行的用户也必须显式保留零计数。"""
    from tests.task_control_profile_app import TaskPerformanceEnvironment
    method=getattr(TaskPerformanceEnvironment,'counts_many',None)
    assert callable(method),'性能核查必须支持批量计数'
    environment=object.__new__(TaskPerformanceEnvironment);calls=[]
    answers={'group_buy_orders':[{'user_id':17,'n':2}],'refund_requests':[],
        'complaint_tickets':[{'user_id':18,'n':1}],'agent_tool_executions':[{'user_id':18,'n':3}]}
    def sql(query,args):
        """只验证驱动SQL结构和实际结果映射，不模拟任何生产业务或HTTP响应。"""
        calls.append((query,args));assert args==('17','18')
        assert 'WHERE user_id IN (%s,%s) GROUP BY user_id' in query
        return answers[query.split(' FROM ')[1].split(' ')[0]]
    environment.sql=sql
    assert method(environment,['17','18'])=={'17':dict(orders=2,refunds=0,complaints=0,tools=0),
        '18':dict(orders=0,refunds=0,complaints=1,tools=3)}
    assert len(calls)==4


def test_failed_fixture_http_keeps_diagnostic_evidence_without_retry(tmp_path):
    """前置HTTP失败必须先保留响应和安全摘要，不丢弃错误正文，也不隐式重发已受理请求。"""
    import httpx,json,pytest
    from tests.task_control_profile_app import TaskPerformanceEnvironment
    assert 'bridge' in TaskPerformanceEnvironment.__dict__,'性能前置失败须保留响应证据，不能仅丢出状态码'
    environment=object.__new__(TaskPerformanceEnvironment);environment.rt=tmp_path
    environment.spring_url='http://127.0.0.1:8117';environment.headers=lambda *args,**kwargs:{};calls=[]
    def respond(request):
        """仅验证驱动的错误留证和单次派发；模拟响应不计任何真实链路或性能通过证据。"""
        calls.append(request);return httpx.Response(400,json={'code':'VALIDATION_ERROR','error':'合成前置失败'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        environment.client=client
        with pytest.raises(httpx.HTTPStatusError):environment.bridge('seed',setup={'paused':1})
    assert len(calls)==1
    assert json.loads((tmp_path/'fixture-failure-private.json').read_text(encoding='utf-8'))['error']=='合成前置失败'
    metadata=json.loads((tmp_path/'fixture-failure.json').read_text(encoding='utf-8'))
    assert metadata['http_status']==400 and metadata['public_error_code']=='VALIDATION_ERROR'
    assert 'error' not in metadata and 'setup' not in metadata


def test_batch_cancel_checks_all_rows_and_rejects_missing_state():
    """批量读取仍逐run核取消状态；少一条或未取消都失败，不能用总行数代替正确性。"""
    import json
    from tests.task_control_profile_app import TaskPerformanceEnvironment
    environment=object.__new__(TaskPerformanceEnvironment);calls=[]
    rows=[dict(run_id='run-1',snapshot=json.dumps(dict(status='cancelled'))),
        dict(run_id='run-2',snapshot=json.dumps(dict(status='cancelled')))]
    def sql(query,args,**kwargs):
        """强制一次参数化读取两个run，旧逐项建连实现会触发指定结构断言。"""
        assert 'run_id IN (' in query,'状态核查必须批量读取全部run'
        calls.append(query);assert args==('run-1','run-2') and kwargs==dict(agent=True)
        return rows
    environment.sql=sql
    fixtures=[dict(runId='run-1'),dict(runId='run-2')]
    assert environment.verify_batch('cancel',fixtures) and len(calls)==1
    rows[1]['snapshot']=json.dumps(dict(status='waiting_input'))
    assert not environment.verify_batch('cancel',fixtures)
    rows.pop()
    assert not environment.verify_batch('cancel',fixtures)


def test_batch_controls_reject_extra_active_or_wrong_target():
    """同批会话仍各自核目标与唯一焦点，另一会话正确不能掩盖本会话恢复错任务。"""
    from tests.task_control_profile_app import TaskPerformanceEnvironment
    environment=object.__new__(TaskPerformanceEnvironment)
    rows=[dict(session_id='session-1',conversation_task_id='target-1',lifecycle='active'),
        dict(session_id='session-1',conversation_task_id='old-1',lifecycle='paused'),
        dict(session_id='session-2',conversation_task_id='target-2',lifecycle='active'),
        dict(session_id='session-2',conversation_task_id='old-2',lifecycle='paused')]
    def sql(query,args):
        """只验证批量观测与目标隔离；任务状态来自测试输入，不产生产品控制回执。"""
        assert 'session_id IN (' in query,'状态核查必须批量读取全部会话'
        assert args==('session-1','session-2');return rows
    environment.sql=sql
    fixtures=[dict(sessionId='session-1',target='target-1',previous='old-1'),
        dict(sessionId='session-2',target='target-2',previous='old-2')]
    assert environment.verify_batch('switch',fixtures)
    rows[1]['lifecycle']='active'
    assert not environment.verify_batch('switch',fixtures)
    rows[1]['lifecycle']='paused';rows[2]['conversation_task_id']='wrong-2'
    assert not environment.verify_batch('switch',fixtures)


def test_real_prefix_requires_owned_protocol_and_no_authorization():
    """已实际建立的前置可复用，但跨会话、错误协议或带旧授权必须拒绝，不能伪造性能停点。"""
    import json,pytest
    from tests.task_control_profile_app import TaskPerformanceEnvironment
    method=getattr(TaskPerformanceEnvironment,'read_real_prefix',None)
    assert callable(method),'真实性能前置必须核对持久身份和无授权状态'
    environment=object.__new__(TaskPerformanceEnvironment)
    original=dict(session_id='session-1',user_id=17,context_protocol_version='2.1',active_run_id='run-1',active_run_status='waiting_input')
    state=dict(sessionId='session-1',userId='17',runId='run-1',contextProtocolVersion='2.1',intent='group_buy_order',
        status='waiting_input',phase='dealId',slots=dict(operation='purchase'))
    def sql(query,args,**kwargs):
        """仅核对私有夹具观察边界，不模拟业务请求；真实来源另须原生库和HTTP回执证明。"""
        if kwargs.get('agent'):return [dict(snapshot=json.dumps(state))]
        assert 'JOIN app_users' in query and args==('session-1','ag03-%','%@example.invalid')
        return [original]
    environment.sql=sql
    row,snapshot=method(environment,'session-1')
    assert row==original and snapshot==state
    # MySQL的JSON空对象/JSON null与SQL NULL都表示没有待确认正文，不能只看字符串真值。
    for empty in ['{}','null',None]:
        original['pending_confirmation']=empty
        assert method(environment,'session-1')[1]==state
    original['pending_confirmation']=json.dumps(dict(action='旧动作'))
    with pytest.raises(AssertionError):method(environment,'session-1')
    original['pending_confirmation']=None
    for field,value in [('sessionId','other-session'),('contextProtocolVersion','2.0'),('prepared',dict(grant='旧授权'))]:
        broken=copy.deepcopy(state);state[field]=value
        with pytest.raises(AssertionError):method(environment,'session-1')
        state.clear();state.update(broken)
