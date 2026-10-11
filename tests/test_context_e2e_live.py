"""CC-10真实上下文验收：公开Spring网关、真实分类/解释模型和双MySQL证据闭环。

仅显式RUN_CONTEXT_LIVE=1运行，连接本任务8083/8093及13316合成库。模型误判、
追问或业务失败均保留原预期，不以改提示响应、伪造工具或跳过难例取得通过。
"""
from pathlib import Path
import hashlib,json,os,time,uuid
import httpx
import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine,text,URL
from urllib.parse import urlsplit
from service.providers import service_database_url


# 必需真实服务不可用时整组明确跳过；最终报告不得把跳过算通过。
pytestmark=pytest.mark.skipif(os.getenv('RUN_CONTEXT_LIVE')!='1',reason='需显式启用CC-10独占真实服务')
ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'.runtime/context-coreference'
WRITES={'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'}


@pytest.fixture(scope='module')
def environment():
    """核对真实入口和独占数据库，连接只在本组使用，结束释放连接池。"""
    native=dotenv_values(os.environ['CONTEXT_TEST_MYSQL_ENV'])
    spring=dotenv_values(os.environ['CONTEXT_LIVE_PRIVATE_ENV'])
    # Agent生产URL转换器按安全约定固定dianping_intent，不能借它解析Spring业务库地址。
    business=urlsplit(spring['DB_URL'].removeprefix('jdbc:'))
    engines=[create_engine(service_database_url(native['DB_URL'],native['DB_USERNAME'],native['DB_PASSWORD'])),
        create_engine(URL.create('mysql+pymysql',username=spring['DB_USERNAME'],password=spring['DB_PASSWORD'],
            host=business.hostname,port=business.port,database=business.path.lstrip('/'),query={'charset':'utf8mb4'}))]
    assert all(engine.url.host=='127.0.0.1' and engine.url.port==13316 for engine in engines)
    assert [engine.url.database for engine in engines]==['dianping_intent','fandazi_context_cc10']
    with httpx.Client(trust_env=False,timeout=10) as client:
        health=client.get('http://127.0.0.1:8093/internal/v2/health')
        assert health.status_code==200 and health.json()['entryPoint']=='service.app:create_app'
        assert 'cc10-candidate-' in health.json()['sourceRoot'],'禁止把展示探针或共享旧服务当候选'
        stores=client.get('http://127.0.0.1:8083/api/stores').json()
        assert stores,'真实种子目录不可用'
    yield dict(agent=engines[0],spring=engines[1],stores=stores,source=health.json()['sourceRoot'])
    for engine in engines:engine.dispose()


@pytest.fixture
def account(environment):
    """每例动态注册不同合成用户，秘密仅驻留内存，断言不打印登录响应或令牌。"""
    with httpx.Client(base_url='http://127.0.0.1:8083',trust_env=False,timeout=150) as client:
        registration=client.post('/api/auth/register',json=dict(username='cc10_'+uuid.uuid4().hex[:18],password=uuid.uuid4().hex))
        assert registration.status_code==201,'合成用户注册失败'
        auth=registration.json();client.headers['Authorization']='Bearer '+auth['token']
        owner=str(auth['user']['id'])
        client.context_enroll=lambda session:enroll_synthetic_scope(environment,owner,session)
        yield client,owner


def message(client,session,query,**selection):
    """公开入口只传文字与受控引用；身份/run/trace/确认由真实Spring维护。"""
    # 只有测试创建并验证归属的合成会话可登记；首次请求尚无epoch时不增加任何条目。
    client.context_enroll(session)
    started=time.perf_counter()
    response=client.post('/api/agent/sessions/'+session+'/messages',
        json=dict(text=query,mode='CONFIRM',clientMessageKey=uuid.uuid4().hex,**selection))
    if response.status_code!=200:
        # 首次HTTP失败也留下公开错误原因；不保存认证头、令牌或响应中的其他私有结构。
        try:failure=response.json().get('message',response.json().get('error'))
        except (ValueError,AttributeError):failure=None
        save_proof('http-failure-'+session,dict(session=session,status_code=response.status_code,message=failure))
    assert response.status_code==200,'公开网关HTTP '+str(response.status_code)
    assert all(key not in response.text for key in ('confirmationGrantId','paymentConfirmationGrantId','confirmationGrant')),'出口泄漏内部凭证'
    return response.json(),round((time.perf_counter()-started)*1000,3)


def business_counts(environment,owner):
    """真实业务增量按合成账户限定，不读取种子账户或其他任务的数据。"""
    with environment['spring'].connect() as connection:
        return {table:connection.execute(text('SELECT COUNT(*) FROM '+table+' WHERE user_id=:owner'),dict(owner=owner)).scalar_one()
            for table in ('group_buy_orders','refund_requests','complaint_tickets')}


def _match_execution(call, executions, receipts):
    """按当前run/trace/task的真实接收审计关联精确版本及SHA256执行键，拒绝缺失或歧义。

    同一run的数量纠正会复用task并递增actionVersion；只匹配任务前缀会把合法的重新
    报价误认成重复执行。先冻结当前轮唯一审计版本，再与实际执行表核对，重复接收保留计数。
    """
    body = call['body']
    received = [row for row in receipts if row.get('runId') == call['run_id']
        and row.get('traceId') == call['trace_id'] and row.get('taskId') == body['task_id']
        and isinstance(row.get('result'), dict) and row['result'].get('ok') is True]
    assert received, 'Spring真实接收/执行审计缺失'
    # 同一真实调用只能有一个正整数动作版本，不能用任意一条正确记录掩盖冲突记录。
    versions = {row.get('actionVersion') for row in received}
    assert len(versions) == 1 and all(type(v) is int and v > 0 for v in versions), '动作版本审计冲突'
    version = next(iter(versions))
    key = call['run_id'] + ':' + body['task_id'] + ':' + str(version)
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    assert all(row.get('executionKeyHash') == key_hash for row in received), '执行身份摘要不符'
    # 精确键和工具名必须同时匹配，其他版本合法执行不属于本次调用。
    matches = [dict(row) for row in executions if row['execution_key'] == key and row['tool_name'] == body['tool_name']]
    assert len(matches) == 1, '发送不等于执行：每个成功调用必须有唯一Spring幂等执行记录'
    return matches[0], received


def execution_proof(environment,owner,session):
    """关联Agent持久发送、Spring持久成功执行和接收审计，重复接收与执行记录分开计数。

    只投影公开账本和动作键/元数据，不读取私有准备凭证或任务snapshot全文。
    """
    parameters=dict(owner=owner,session=session)
    with environment['agent'].connect() as connection:
        events=connection.execute(text("SELECT e.event FROM conversation_events e JOIN conversation_scopes s ON e.scope_key=s.scope_key "
            "WHERE s.user_id=:owner AND s.session_id=:session ORDER BY e.turn_seq,e.event_seq"),parameters).scalars().all()
    events=[json.loads(value) if isinstance(value,str) else value for value in events]
    calls=[value for value in events if value['kind']=='tool_call']
    with environment['spring'].connect() as connection:
        executions=connection.execute(text('SELECT execution_key,tool_name FROM agent_tool_executions WHERE user_id=:owner AND session_id=:session'),parameters).mappings().all()
        receipts=connection.execute(text("SELECT payload FROM agent_events WHERE user_id=:owner AND session_id=:session AND type='tool_result'"),parameters).scalars().all()
    receipts=[json.loads(value) if isinstance(value,str) else value for value in receipts]
    identities=[]
    for call in calls:
        body=call['body'];matched,received=_match_execution(call,executions,receipts)
        version=int(matched['execution_key'].rsplit(':',1)[1])
        identities.append(dict(tool=body['tool_name'],run=call['run_id'],trace=call['trace_id'],task=body['task_id'],
            action_version=version,arguments=body['arguments'],receipts=len(received),executions=1))
    return dict(calls=identities,executions=len(executions),closed_turns=sum(row['kind']=='turn_closed' for row in events))


def save_proof(case,proof):
    """报告只保存合成公开事实和指标；结果不包含JWT、随机密码或内部确认授权。"""
    output=Path(os.getenv('CONTEXT_LIVE_OUTPUT',str(RUNTIME/'cc10-live-development')));output.mkdir(parents=True,exist_ok=True)
    (output/(case+'.json')).write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf-8')


# 人工冻结的十三类正常场景：必需工具与副作用预期独立于实际模型输出。
CASES=[
    ('greeting','你好',()),('chitchat','给我讲一个关于月亮的小故事',()),
    ('store_recommendation','推荐几家餐厅',()),
    ('deal_recommendation','查询门店{store}的团购套餐',('list_deal_packages',)),
    ('store_info','查询门店{store}的地址和营业时间',('get_store_detail',)),
    ('review_query','查看门店{store}的公开评价',('search_reviews',)),
    ('group_buy_order','查询我的团购订单',('list_user_orders',)),
    ('coupon','查询我的优惠券',('query_coupon',)),
    ('refund_after_sale','查询我的团购券退款资格',('list_user_vouchers',)),
    ('complaint','查询投诉处理进度',()),('faq','平台支持哪些登录方式',('query_faq',)),
    ('out_of_scope','帮我预测股票明天涨跌',()),
    ('composite','查询我的团购订单，并查询平台账号登录帮助',('list_user_orders','query_faq')),
]


@pytest.mark.parametrize('intent,template,required',CASES,ids=[item[0] for item in CASES])
def test_thirteen_live_normal_cases_without_side_effects(environment,account,intent,template,required):
    """真实模型标签与必需工具分别断言；即使回答COMPLETED也不能掩盖错分、缺工具或业务写入。"""
    client,owner=account;session=str(uuid.uuid4());before=business_counts(environment,owner)
    query=template.format(store=environment['stores'][0]['publicId'])
    result,elapsed=message(client,session,query)
    observed=next((row['payload'].get('intent') for row in result.get('events',[]) if row['type']=='intent_decided'),None)
    proof=execution_proof(environment,owner,session);after=business_counts(environment,owner)
    tools=[row['tool'] for row in proof['calls']]
    save_proof('normal-'+intent,dict(expected_intent=intent,observed_intent=observed,required_tools=required,
        status=result['status'],query=query,session=session,elapsed_ms=elapsed,execution=proof,business_before=before,business_after=after,source=environment['source']))
    assert before==after,'纯查询或无工具类不得增加订单、退款或投诉'
    assert not WRITES.intersection(tools),'无确认场景不得执行四种业务写动作'
    assert observed==intent,'真实分类错误：'+str(observed)
    assert result['status']!='FAILED','真实执行失败'
    assert set(required)<=set(tools),'真实必需工具未执行：'+str(tools)


def enroll_synthetic_scope(environment,owner,session):
    """从真实Spring记录取epoch，核对动态cc10_账户后登记完整scope；不信任客户端提交epoch。

    清单位于忽略目录，测试驱动只能授权本任务新建账户，不能把未知用户或任意ID加入。
    """
    from conversation.models import ConversationScope
    source=Path(os.environ['CONTEXT_SYNTHETIC_SCOPE_FILE'])
    assert source.resolve().parent==RUNTIME.resolve(),'白名单必须位于本任务私有运行目录'
    with environment['spring'].connect() as connection:
        row=connection.execute(text('SELECT s.conversation_epoch,u.username FROM agent_sessions s JOIN app_users u ON u.id=s.user_id '
            'WHERE s.user_id=:owner AND s.session_id=:session'),dict(owner=owner,session=session)).mappings().one_or_none()
    if row is None:return
    assert row['username'].startswith('cc10_') and row['conversation_epoch'],'只允许本轮合成账户和真实epoch'
    scope=ConversationScope(user_id=owner,session_id=session,epoch=row['conversation_epoch'])
    value=json.loads(source.read_text(encoding='utf-8'))
    assert value['purpose']=='cc10_synthetic_only' and value['database']==dict(host='127.0.0.1',port=13316,name='dianping_intent')
    value['scope_keys']=sorted(set(value['scope_keys'])|{scope.key})
    temporary=source.with_suffix('.tmp');temporary.write_text(json.dumps(value),encoding='utf-8');temporary.replace(source)


def test_live_list_second_purchase_and_cancel(environment,account):
    """真实列表第二项只能绑定原展示对象；报价和取消均不得新增订单，防止点击选择被当提交授权。"""
    client,owner=account;session=str(uuid.uuid4());before=business_counts(environment,owner);turns=[]
    def send(query,**selection):
        """每轮及时落安全证据，即使后续失败也保留最早失败点；不修改冻结预期。"""
        result,elapsed=message(client,session,query,**selection)
        turns.append(dict(query=query,status=result['status'],message=result.get('message'),cards=result.get('cards',[]),elapsed_ms=elapsed))
        save_proof('multi-second-quote-cancel',dict(session=session,turns=turns,business_before=before,
            business_after=business_counts(environment,owner),execution=execution_proof(environment,owner,session)))
        return result
    result=send('查询门店'+environment['stores'][0]['publicId']+'的团购套餐')
    cards=[row for row in result['cards'] if row.get('type')=='deal']
    assert len(cards)>=2,'必须由真实列表提供至少两个套餐，不注入虚构候选'
    second=cards[1];ref={key:second['presentation'][key] for key in ('presentationId','version','ordinal')}
    result=send('查询第二个套餐的详情',selectionRef=ref)
    proof=execution_proof(environment,owner,session)
    assert any(row['tool']=='get_deal_detail' and row['arguments'].get('dealId')==second['resourceId'] for row in proof['calls']),'第二项未查询正确真实套餐'
    assert result['status']=='COMPLETED','第二项详情应完成而非不明确追问'
    result=send('购买套餐'+second['resourceId']+'，数量1份')
    assert result['status']=='AWAITING_CONFIRMATION','明确购买只进入报价确认'
    proof=execution_proof(environment,owner,session)
    assert any(row['tool']=='create_purchase_quote' for row in proof['calls']),'真实报价工具未执行'
    assert business_counts(environment,owner)==before,'报价不应写订单'
    result=send('取消')
    # 冻结公开契约将内部CANCELLED映射为COMPLETED；必须同时核对取消动作和内部终态。
    assert result['status']=='COMPLETED' and result.get('nextAction')=='cancelled' and '取消' in result['message'],'取消应结束当前任务'
    with environment['agent'].connect() as connection:
        phases=connection.execute(text("SELECT JSON_UNQUOTE(JSON_EXTRACT(snapshot,'$.status')) FROM agent_service_runs WHERE user_id=:owner AND session_id=:session ORDER BY updated_at DESC LIMIT 1"),dict(owner=owner,session=session)).scalar_one()
    assert phases=='cancelled','公开完成不能掩盖内部未取消'
    proof=execution_proof(environment,owner,session)
    assert not WRITES.intersection(row['tool'] for row in proof['calls']),'没有明确确认不得执行写入'
    assert business_counts(environment,owner)==before,'取消后业务增量必须为0'


def test_live_multiple_lists_require_clarification_without_selection(environment,account):
    """两份真实展示列表的第二项不同，未关联列表必须澄清，不能默认最新列表或焦点。"""
    client,owner=account;session=str(uuid.uuid4());before=business_counts(environment,owner);turns=[]
    for store in environment['stores'][:2]:
        query='查询门店'+store['publicId']+'的团购套餐';result,elapsed=message(client,session,query)
        turns.append(dict(query=query,status=result['status'],elapsed_ms=elapsed))
        assert result['status']=='COMPLETED' and len(result['cards'])>=2,'两份目录必须实际返回不同真实列表'
    previous=execution_proof(environment,owner,session)
    result,elapsed=message(client,session,'查询第二个套餐的详情')
    after=execution_proof(environment,owner,session)
    save_proof('multi-list-ambiguity',dict(session=session,turns=turns,status=result['status'],message=result.get('message'),
        elapsed_ms=elapsed,execution_before=previous,execution_after=after,business_before=before,business_after=business_counts(environment,owner)))
    assert result['status']=='NEEDS_INPUT','未指定哪份列表必须澄清'
    assert after['executions']==previous['executions'],'歧义未消除不能先查询任意第二项'
    assert business_counts(environment,owner)==before


def test_live_remote_reference_uses_earliest_verified_store(environment,account):
    """跨越近三轮后仍回到最早单独查询的门店，不能误用后来详情的焦点或编造资源ID。"""
    client,owner=account;session=str(uuid.uuid4());before=business_counts(environment,owner);turns=[]
    first,second=environment['stores'][:2]
    queries=['查询门店'+first['publicId']+'的地址','查询门店'+second['publicId']+'的地址']+['平台支持哪些登录方式']*3
    for query in queries:
        result,elapsed=message(client,session,query);turns.append(dict(query=query,status=result['status'],elapsed_ms=elapsed))
        # 前缀每轮先保存实际结果再断言，防止尚未到远期回指就失败时丢失最早失败点。
        save_proof('remote-earliest-prefix',dict(session=session,turns=turns,message=result.get('message'),
            business_before=before,business_after=business_counts(environment,owner),execution=execution_proof(environment,owner,session)))
        assert result['status']=='COMPLETED','人工冻结前缀必须实际完成'
    previous=execution_proof(environment,owner,session)
    result,elapsed=message(client,session,'最早单独查询的那家门店地址再给我')
    after=execution_proof(environment,owner,session);calls=after['calls'][len(previous['calls']):]
    save_proof('remote-earliest-store',dict(session=session,turns=turns,status=result['status'],message=result.get('message'),
        expected_store=first['publicId'],elapsed_ms=elapsed,execution=calls,business_before=before,business_after=business_counts(environment,owner)))
    assert result['status']=='COMPLETED','证据完整的最初门店应能完成查询'
    assert any(row['tool']=='get_store_detail' and row['arguments'].get('storeId')==first['publicId'] for row in calls),'远期回指未使用最早真实门店'
    assert not any(row['arguments'].get('storeId')==second['publicId'] for row in calls),'不能误用后来焦点'
    assert business_counts(environment,owner)==before
