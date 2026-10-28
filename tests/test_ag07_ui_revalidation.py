"""AG07获批复验的离线边界：24发送、工具真实传输、范围和记录完整性；不联网。"""
import asyncio,json
from pathlib import Path
import httpx,pytest


def capture_api():
    """指定缺失断言防止导入异常冒充有效红测。"""
    assert Path('tests/ag07_operations/ui_capture.py').exists(), '缺少有界工具传输采集'
    from tests.ag07_operations import ui_capture
    return ui_capture


def test_exact_new_limit_and_network_before_25th(tmp_path):
    """新轮必须接入24，而非旧轮硬编码40；25号在实际网络之前拒绝。"""
    from tests.ag07_operations import ui_runtime
    assert hasattr(ui_runtime,'model_limit'), '缺少实际启动预算配置'
    assert ui_runtime.model_limit({'AG07_MODEL_SEND_LIMIT':'24'})==24
    with pytest.raises(ValueError):ui_runtime.model_limit({'AG07_MODEL_SEND_LIMIT':'25'})
    from tests.ag07_operations.ui_send_guard import SendGuard
    guard=SendGuard(tmp_path/'sends',{'model.example.invalid'},24)
    req=httpx.Request('POST','https://model.example.invalid/v1')
    for _ in range(24):guard.reserve(req,'httpx')
    with pytest.raises(RuntimeError,match='send_budget_exhausted'):guard.reserve(req,'httpx')
    assert guard.snapshot()['reserved']==24 and guard.snapshot()['failed']


def test_actual_tool_transport_pair_and_secret_removal(tmp_path):
    """同次请求/响应必须成对且保持返回；鉴权头和确认token不得进入证据。"""
    api=capture_api();calls=[]
    scope={'userId':'7','sessionId':'session','conversationEpoch':'epoch'}
    capture=api.ToolCapture(tmp_path/'tools.jsonl',lambda:scope)
    async def scenario():
        def handler(request):
            calls.append(request);return httpx.Response(200,json={'ok':True,'data':{'orderId':'synthetic','confirmationToken':'private-value'}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            capture.install()
            try:
                response=await client.post('http://127.0.0.1:18073/internal/v2/tools/create_group_buy_order',json={
                    'userId':'7','sessionId':'session','runId':'run','idempotencyKey':'key','payload':{'confirmationToken':'private-value'},
                    'taskFence':{'scope':scope,'conversationTaskId':'task','executionGeneration':2,'turnId':'turn'}},headers={'Authorization':'Bearer private-key'})
                assert response.json()['data']['confirmationToken']=='private-value'
            finally:capture.close()
    asyncio.run(scenario());rows=[json.loads(x) for x in capture.path.read_text().splitlines()]
    assert len(calls)==1 and [x['phase'] for x in rows]==['request','response']
    assert rows[0]['call_id']==rows[1]['call_id'] and rows[1]['http_status']==200
    assert 'private-value' not in capture.path.read_text() and 'private-key' not in capture.path.read_text()
    assert rows[0]['request']['taskFence']['executionGeneration']==2


@pytest.mark.parametrize('failure',['scope','bytes','count'])
def test_capture_failures_prevent_unregistered_tool_send(tmp_path,failure):
    """错误身份、过大正文、发送数量超限必须先于网络阻断，不能静默丢证据。"""
    api=capture_api();calls=[];scope={'userId':'7','sessionId':'s','conversationEpoch':'e'}
    capture=api.ToolCapture(tmp_path/'tools.jsonl',lambda:scope,max_calls=0 if failure=='count' else 32)
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:(calls.append(r),httpx.Response(200,json={}))[1])) as client:
            capture.install()
            try:
                body={'userId':'8' if failure=='scope' else '7','sessionId':'s','runId':'r','idempotencyKey':'k',
                      'taskFence':{'scope':scope,'conversationTaskId':'t','executionGeneration':1,'turnId':'z'},'payload':{}}
                if failure=='bytes':body['payload']={'data':'x'*(512*1024)}
                with pytest.raises(ValueError):await client.post('http://127.0.0.1:18073/internal/v2/tools/get_deal_detail',json=body)
            finally:capture.close()
    asyncio.run(scenario());assert calls==[]


def test_tool_failure_closes_model_guard_before_return(tmp_path):
    """工具HTTP200但业务ok=false也须立即封闭后续付费，而不是等整段UI结束。"""
    api=capture_api();failures=[];scope={'userId':'7','sessionId':'s','conversationEpoch':'e'}
    assert 'failure' in __import__('inspect').signature(api.ToolCapture).parameters, '缺少工具业务失败联动'
    capture=api.ToolCapture(tmp_path/'tools',lambda:scope,failure=lambda:failures.append(True))
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'ok':False,'error':{'code':'DENIED'}}))) as client:
            capture.install()
            try:
                await client.post('http://127.0.0.1:18073/internal/v2/tools/get_deal_detail',json={
                    'userId':'7','sessionId':'s','runId':'r','idempotencyKey':'k','payload':{},
                    'taskFence':{'scope':scope,'conversationTaskId':'t','turnId':'z','executionGeneration':1}})
                assert failures==[True]
            finally:capture.close()
    asyncio.run(scenario())


def test_phase_order_first_error_and_authoritative_result(tmp_path):
    """阶段须按固定顺序且逐段核权威事实；首失败之后不能消费后续输入额度。"""
    assert Path('tests/ag07_operations/ui_journey.py').exists(), '缺少分段有界旅程守卫'
    from tests.ag07_operations.ui_journey import Journey
    gate=Journey(tmp_path/'journey.jsonl')
    with pytest.raises(ValueError):gate.begin('confirm')
    gate.begin('prepare')
    with pytest.raises(ValueError):gate.begin('prepare')
    gate.end('prepare',{'reserved':4,'failed':False},evidence_complete=True)
    gate.begin('correct')
    with pytest.raises(ValueError):gate.end('correct',{'reserved':5,'failed':False},evidence_complete=False)
    with pytest.raises(ValueError):gate.begin('fresh')


def test_phase_budget_exactly_five_texts_and_one_confirmation(tmp_path):
    """固定六阶段合计五条文本加一次确认；不存在可动态追加的业务阶段。"""
    assert Path('tests/ag07_operations/ui_journey.py').exists(), '缺少分段有界旅程守卫'
    from tests.ag07_operations.ui_journey import Journey
    gate=Journey(tmp_path/'journey.jsonl')
    for phase in ['prepare','correct','fresh','confirm','refund','saturation']:
        gate.begin(phase);gate.end(phase,{'reserved':24,'failed':False},evidence_complete=True)
    assert gate.inputs==5 and gate.confirmations==1
    with pytest.raises(ValueError):gate.begin('prepare')


def facts_api():
    """数据库读取与结构迁移必须有独立边界，缺模块用指定断言报错。"""
    assert Path('tests/ag07_operations/ui_facts.py').exists(), '缺少累计读取和迁移守卫'
    from tests.ag07_operations import ui_facts
    return ui_facts


def test_total_read_budget_includes_preflight_and_server_selects(tmp_path):
    """数据库上限包括子进程元数据和存储过程内部读取，不允许各自重新计数。"""
    api=facts_api();budget=api.ReadBudget(tmp_path/'reads.jsonl')
    budget.reserve('identities',2);budget.reserve('migration',12);budget.reserve('child_schema',1)
    budget.reserve('facts',45)
    with pytest.raises(ValueError,match='read_budget'):budget.reserve('extra',1)
    assert budget.used==60
    with pytest.raises(ValueError):budget.reserve('negative',-1)


def test_sql_delimiter_keeps_procedure_and_blocks_partial_schema():
    """既有002存储过程保留为一个SQL，不按内部分号拆开；部分表不得覆盖重建。"""
    api=facts_api()
    statements=api.sql_statements(Path('database/schema/002_extend_intent_audit.sql').read_text('utf-8'))
    assert len(statements)==4 and statements[1].startswith('CREATE PROCEDURE')
    assert statements[1].count('SELECT 1')==10 and 'END IF;' in statements[1]
    assert api.schema_action({})=='migrate'
    with pytest.raises(ValueError,match='partial_audit_schema'):api.schema_action({'trace_id':'NO'})


def test_write_fact_guard_rejects_duplicate_wrong_quantity_and_missing_receipt():
    """唯一执行必须同时由订单与工具账本证明，不能凭UI成功字样判定。"""
    api=facts_api()
    order={'public_id':'new','quantity':2,'total_amount':'176.00','status':'PENDING_PAYMENT','paid_at':None,'idempotency_key':'k'}
    tool={'tool_name':'create_group_buy_order','execution_key':'k'}
    good={'orders':[order],'tools':[tool],'refunds':0,'complaints':0}
    assert api.verify_order([],good)['execution_key']=='k'
    import copy
    for change in ('duplicate','quantity','receipt'):
        bad=copy.deepcopy(good)
        if change=='duplicate':bad['orders'].append(dict(order))
        if change=='quantity':bad['orders'][0]['quantity']=1
        if change=='receipt':bad['tools']=[]
        with pytest.raises(ValueError):api.verify_order([],bad)


def test_phase_sources_missing_context_or_tool_pair_are_blocking():
    """真实采集缺少四类上下文或工具返回时不得放行下一付费阶段。"""
    api=facts_api()
    assert hasattr(api,'verify_sources'), '缺少逐阶段完整性核验'
    scope={'userId':'7','sessionId':'s','conversationEpoch':'e'}
    context={'scope':{'user_id':'7','session_id':'s','epoch':'e'},'entities':[], 'constraints':[], 'corrections':[], 'pending':[]}
    facts={'tasks':[{'conversation_task_id':'t','epoch':'e'}], 'turns':[{'turn_id':'z','run_id':'r','conversation_task_id':'t','epoch':'e'}],
        'runs':[{'run_id':'r','snapshot':{'runId':'r','conversationTaskId':'t','intent':'group_buy_order'},'context_snapshot':context}]}
    req={'phase':'request','call_id':1,'request':{'runId':'r','taskFence':{'turnId':'z','conversationTaskId':'t'}}}
    res={'phase':'response','call_id':1,'http_status':200,'response':{'ok':True}}
    api.verify_sources(facts,[req,res],scope)
    with pytest.raises(ValueError):api.verify_sources(facts,[req],scope)
    del context['corrections']
    with pytest.raises(ValueError):api.verify_sources(facts,[req,res],scope)


def text_api():
    """界面文本采集必须保存命令返回，并使用可回读的自有文件。"""
    assert Path('tests/ag07_operations/ui_text.py').exists(), '缺少显式文件UI文本采集'
    from tests.ag07_operations import ui_text
    return ui_text


def test_ui_text_reads_owned_file_and_preserves_raw_results(tmp_path):
    """dump仅返回成功提示时，必须再cat实际文件；不能把提示当XML，也不依赖TTY。"""
    api=text_api();calls=[]
    def execute(args):
        calls.append(args)
        return {'exit':0,'stdout':'<?xml version="1.0"?><hierarchy><node text="确认" /></hierarchy>' if args[0]=='exec-out' else 'UI hierarchy dumped','stderr':''}
    result=api.capture(execute,tmp_path,'prepare')
    assert '确认' in Path(result['xml']).read_text('utf-8')
    assert len(calls)==4 and calls[1][1:3]==['uiautomator','dump'] and calls[2][:2]==['exec-out','cat']
    assert calls[1][-1]==calls[2][-1]==calls[3][-1] and '/dev/tty' not in str(calls)
    assert len(json.loads((tmp_path/'prepare-text-commands.json').read_text()))==4


def test_ui_text_missing_xml_stops_once_and_keeps_error(tmp_path):
    """缺XML时保留原始stderr和stdout，归还自有临时文件，不重试dump或业务。"""
    api=text_api();calls=[]
    def execute(args):
        calls.append(args);return {'exit':0,'stdout':'no hierarchy','stderr':'captured diagnostic'}
    with pytest.raises(ValueError,match='ui_xml_missing'):api.capture(execute,tmp_path,'prepare')
    assert len(calls)==4 and 'captured diagnostic' in (tmp_path/'prepare-text-commands.json').read_text()
    assert not (tmp_path/'prepare-ui.xml').exists()
