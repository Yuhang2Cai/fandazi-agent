"""CC-09 实际状态机接入测试：真实会话数据库，模型/Spring边界使用合成替身。

核对执行工具、参数、检查点与账本；不把替身测试称为真实 Spring 或在线模型验收。
"""
import asyncio
import inspect
import json
import pytest
from intent.models import ModelDecision
from service.engine import RunEngine
from service.models import RunRequest,ToolFailure
from service.providers import ModelExtractor
from tests.test_agent_service_api import MemoryStore,Tools
from tests.test_context_interpretation import Model,output
from tests.test_context_session import settings
from tests.test_conversation_store import repository
from tests.test_agent_service_reads import store_row,deal_row,STORE_ID,DEAL_ID


def test_composite_planner_receives_the_only_trusted_store_binding():
    """复合规划必须接收唯一且未排除的已验证门店，避免再次搜索后丢失已知对象。"""
    from service.dag_runtime import _trusted_binding_context

    context = _trusted_binding_context({}, [
        dict(resource_type='store', resource_id='store-a', excluded=False),
    ])

    assert context == {'selectedStoreId': 'store-a'}


def test_composite_planner_does_not_guess_between_multiple_store_bindings():
    """存在多个可用门店时不得任选其一；规划器应保留歧义并触发后续澄清。"""
    from service.dag_runtime import _trusted_binding_context

    context = _trusted_binding_context({}, [
        dict(resource_type='store', resource_id='store-a', excluded=False),
        dict(resource_type='store', resource_id='store-b', excluded=False),
    ])

    assert context == {}


def test_explicit_page_context_wins_over_historical_binding():
    """当前页面的显式对象优先于历史绑定，防止复合规划回退到已离开的旧对象。"""
    from service.dag_runtime import _trusted_binding_context

    context = _trusted_binding_context({'selectedStoreId': 'store-current'}, [
        dict(resource_type='store', resource_id='store-history', excluded=False),
    ])

    assert context == {'selectedStoreId': 'store-current'}


def engine_case(repository,intent,payload):
    """创建每例隔离引擎，要求新注入接口存在，不复用共享服务或真实用户数据。"""
    assert 'context_settings' in inspect.signature(RunEngine).parameters,'CC-09 尚未接入生产状态机上下文'
    from conversation.intent_policy import IntentPolicy
    from conversation.resolver import resolve
    ledger,scope,_=repository;model=Model(payload);runs=MemoryStore();tools=Tools()
    class Classifier:
        """只替代分类模型，实际调用延迟供应器以验证线程内读取及相同快照。"""
        def decide(self,query,trace_id,context_supplier=None):
            """保留当前原句，模型分类质量不计入本组执行证据。"""
            if context_supplier is not None:context_supplier()
            return ModelDecision(intent,1,{intent:1})
    config=settings(window_tokens=200000)
    engine=RunEngine(Classifier(),ModelExtractor(model),tools,runs,conversation_store=ledger,context_resolver=resolve,
        context_settings=config,intent_policy=IntentPolicy.load())
    return engine,scope,ledger,runs,tools,model


def run(case,query,turn=1,**context):
    """执行可信2.1合成输入并捕获实际事件；完整权限接口另由HTTP回归覆盖。"""
    engine,scope,*_=case;events=[]
    request=RunRequest(schemaVersion='2.1',userId=scope.user_id,sessionId=scope.session_id,runId='run-current',traceId=f'trace-{turn}',query=query,
        context={**dict(mode='confirm',confirmationAccepted=False,conversationSource=dict(sourceMessageId=f'source-{turn}',
            conversationEpoch=scope.epoch,turnSequence=turn,historyRecorded=True)),**context})
    async def emit(kind,payload,status='running',**metadata):
        """记录状态机真实输出顺序，不生成虚假的成功工具记录。"""
        events.append(dict(kind=kind,payload=payload,status=status))
    asyncio.run(engine.execute(request,emit));return events


def test_invalid_interpretation_retains_safe_failure_code(repository):
    """真实账本中的解释拒绝须可定位，且不会执行查询工具或保存非法模型槽位。"""
    case=engine_case(repository,'store_info',output(confidence=0.4))
    events=run(case,'查询')
    saved=case[3].load('run-current')
    assert saved.get('contextInterpretationFailure')=={'reasonCode':'low_confidence'}
    assert saved['contextClarification']['kind']=='purpose'
    assert not case[4].calls and saved['slots']=={}
    assert events[-1]['kind']=='input_required'


def test_refund_query_only_reads_and_records_closed_turn(repository):
    """查询退款资格不准备退款；账本保留真实工具来源、答复和闭合轮次。"""
    case=engine_case(repository,'refund_after_sale',output());events=run(case,'查询')
    _,scope,ledger,runs,tools,model=case
    assert [row[0] for row in tools.calls]==['list_user_vouchers']
    assert events[-1]['kind']=='run_completed' and '到账' not in events[-1]['payload']['message']
    kinds=[row.kind for row in ledger.load_snapshot(scope).events]
    assert 'tool_call' in kinds and 'tool_result' in kinds and 'assistant' in kinds and kinds[-1]=='turn_closed'
    assert runs.load('run-current')['contextPurpose']=='query' and len(model.calls)==1


def test_real_ledger_tool_result_links_the_actual_call_event(repository):
    """经生产引擎登记的结果必须引用同账本真实调用，不能以虚构tool:trace替代事件来源。"""
    case=engine_case(repository,'store_info',output('query',slots={'storeId':STORE_ID}))
    case[0].tools=ReadTools()
    assert run(case,'查询 '+STORE_ID)[-1]['kind']=='run_completed'
    snapshot=case[2].load_snapshot(case[1]);calls={row.source_id+':'+str(row.event_seq):row for row in snapshot.events if row.kind=='tool_call'}
    result=next(row for row in snapshot.events if row.kind=='tool_result')
    refs=result.body['tool_call_refs']
    assert len(refs)==1 and refs[0] in calls,'工具结果必须成对引用真实来源事件'
    assert calls[refs[0]].run_id==result.run_id
    assert calls[refs[0]].body['arguments']['storeId']==STORE_ID


@pytest.mark.parametrize('intent,purpose',[('complaint','query'),('review_query','unsupported'),('group_buy_order','pay')])
def test_capability_gap_never_enters_prepare_submit_or_recreate(repository,intent,purpose):
    """投诉进度/发布评价/独立支付缺合法凭证，只解释能力边界，不冒充完成或重建订单。"""
    case=engine_case(repository,intent,output(purpose));events=run(case,'查询')
    assert case[4].calls==[] and events[-1]['kind']=='run_completed'


def test_raw_page_conflict_and_invalid_purpose_have_zero_tools(repository):
    """原句ID与页面ID冲突必须等待；缺目的不能沿退款历史写目的准备。"""
    case=engine_case(repository,'store_info',output(slots={'storeId':'store-b'}))
    events=run(case,'查询 store-b',selectedStoreId='store-a')
    assert case[4].calls==[] and events[-1]['kind']=='input_required'


def test_unverified_voucher_is_read_before_refund_preparation(repository):
    """用户明确券号不是已验证身份，先查本人券列表，再准备，并保留原文原因。"""
    case=engine_case(repository,'refund_after_sale',output('prepare_refund',slots={'voucherId':'fixture-voucher-1','reason':'查询'}))
    events=run(case,'查询 fixture-voucher-1')
    assert [row[0] for row in case[4].calls]==['list_user_vouchers','prepare_refund']
    assert events[-1]['kind']=='confirmation_required' and not any(row[0]=='request_refund' for row in case[4].calls)


def test_policy_blocks_tool_before_inflight_marker(repository):
    """query目的直接调用写工具被拒绝，既不发Spring请求也不写inFlightWrite。"""
    case=engine_case(repository,'refund_after_sale',output());engine,scope,*_=case
    state=dict(runId='run-current',userId=scope.user_id,sessionId=scope.session_id,intent='refund_after_sale',phase='confirmation',
        contextPurpose='query',slots={},status='waiting_confirmation',actionVersion=1)
    request=RunRequest(schemaVersion='2.1',userId=scope.user_id,sessionId=scope.session_id,runId='run-current',traceId='trace',query='查询',context={})
    async def emit(*args):
        """拒绝发生在步骤输出和请求发送之前。"""
        pass
    with pytest.raises(ToolFailure):asyncio.run(engine._call(state,request,emit,'request_refund',{'voucherId':'fixture-voucher-1','reason':'查询','confirmationGrantId':'synthetic'},'提交'))
    assert case[4].calls==[] and 'inFlightWrite' not in state


def test_changed_reason_invalidates_confirmation_and_requires_fresh_prepare(repository):
    """确认阶段改原因，即使同时收到旧确认布尔，也只能重新准备，不能提交旧原因。"""
    case=engine_case(repository,'refund_after_sale',output('prepare_refund',slots={'voucherId':'fixture-voucher-1','reason':'查询'}))
    run(case,'查询 fixture-voucher-1')
    case[5].result=output('prepare_refund',turn_role='correction',slots={'reason':'行程变化'},purpose_evidence='行程变化')
    events=run(case,'行程变化',2,confirmationAccepted=True)
    assert [row[0] for row in case[4].calls].count('prepare_refund')==2
    assert not any(row[0]=='request_refund' for row in case[4].calls) and events[-1]['kind']=='confirmation_required'
    state=case[3].load('run-current');assert state['slots']['reason']=='行程变化' and state['actionVersion']==2
    final=run(case,'确认退款',3,confirmationAccepted=True)
    assert final[-1]['kind']=='run_completed' and sum(row[0]=='request_refund' for row in case[4].calls)==1


def test_new_context_dag_restores_checkpoint_without_repeating_reads_or_prepare(repository):
    """新路径逐目标核验后先读券再准备；重建引擎/新轮确认仅执行未完成的原写节点。"""
    from dag.models import DAGGoal,DAGTask,DAGPlan
    case=engine_case(repository,'composite',output());engine=case[0]
    class Planner:
        """明确两个用户目标，实际DAG验证/执行/检查点仍使用生产代码。"""
        async def plan(self,request,feedback=()):
            """退款读取和准备属于g1，优惠券读取属于g2，不能共享资源或准备凭证。"""
            goals=(DAGGoal('g1','申请退款','申请退款 fixture-voucher-1 原因行程变化','planned','refund_after_sale','prepare_refund'),
                DAGGoal('g2','查看优惠券','查看优惠券','planned','coupon','query'))
            tasks=(DAGTask('vouchers','refund_after_sale','list_user_vouchers',{},goal_ids=('g1',)),
                DAGTask('prepare','refund_after_sale','prepare_refund',{'voucherId':'fixture-voucher-1'},('vouchers',),goal_ids=('g1',)),
                DAGTask('refund','refund_after_sale','request_refund',{'voucherId':'${prepare.voucherId}','reason':'行程变化',
                    'confirmationGrantId':'${prepare.confirmationGrantId}'},('prepare',),True,('g1',)),
                DAGTask('coupon','coupon','query_coupon',{},goal_ids=('g2',)))
            return DAGPlan('plan-context','synthetic-test','context-r1',tasks,goals)
    class CompositeTools(Tools):
        """合成优惠券支路无副作用，其他返回仍由完整工具契约验证。"""
        async def invoke(self,name,payload,request,task_id,action_version=1):
            """记录实际工具边界，不用计划节点数冒充执行次数。"""
            if name=='query_coupon':self.calls.append((name,payload,request.run_id,task_id));return {'coupons':[]}
            return await super().invoke(name,payload,request,task_id,action_version)
    engine.planner=Planner();engine.tools=CompositeTools()
    first=run(case,'申请退款 fixture-voucher-1 原因行程变化；查看优惠券')
    assert first[-1]['kind']=='confirmation_required'
    second=run(case,'确认退款',2,confirmationAccepted=True)
    assert second[-1]['kind']=='run_completed'
    assert sorted(row[0] for row in engine.tools.calls)==['list_user_vouchers','prepare_refund','query_coupon','request_refund']


class ReadTools(Tools):
    """支持已有只读工具的合成响应，完整输出仍通过生产工具Schema与公开投影。"""
    async def invoke(self,name,payload,request,task_id,action_version=1):
        """不允许准备/提交，按调用边界记录工具和参数。"""
        self.calls.append((name,payload,request.run_id,task_id))
        values={'search_stores':{'stores':[store_row()]},'get_store_detail':{'store':store_row()},
            'get_deal_detail':{'deal':deal_row()},'list_deal_packages':{'deals':[deal_row()]},
            'search_reviews':{'reviews':[]},'query_coupon':{'coupons':[]}}
        assert name in values,'只读场景不得执行准备或提交';return values[name]


@pytest.mark.parametrize('intent,slots,expected',[
    ('deal_recommendation',{'dealId':DEAL_ID},[('get_deal_detail',{'dealId':DEAL_ID})]),
    ('review_query',{'dealId':DEAL_ID,'rating':2,'page':1},[('get_deal_detail',{'dealId':DEAL_ID}),
        ('search_reviews',{'storeId':STORE_ID,'dealId':DEAL_ID,'rating':2,'page':1})]),
    ('coupon',{'dealId':DEAL_ID},[('query_coupon',{'dealId':DEAL_ID})])])
def test_supported_read_fields_and_deal_relation_are_preserved(repository,intent,slots,expected):
    """指定套餐可直接查详情，套餐评价按真实归属取storeId，优惠券只使用支持的适用参数。"""
    case=engine_case(repository,intent,output(slots=slots));case[0].tools=ReadTools()
    events=run(case,'查询 '+DEAL_ID+' 评分2 第1页')
    assert [(row[0],row[1]) for row in case[0].tools.calls]==expected
    assert events[-1]['kind']=='run_completed'


def test_grounded_budget_becomes_filter_and_unsupported_condition_is_disclosed(repository):
    """人均80元落入门店maxPriceCents；停车不能核验时明确未知，不能宣称全部条件满足。"""
    query='查询 人均80元 要停车';raw={'field':'budget_per_person_cents','value':8000,'raw':'人均80元','start':3,'end':8,
        'operation':'set','scope':'current_run','confidence':0.99,'goal_ref':None,'supersedes':None}
    case=engine_case(repository,'store_recommendation',output(candidates=[raw],unsupported_conditions=['停车']))
    case[0].tools=ReadTools();events=run(case,query)
    assert case[0].tools.calls[0][1]['maxPriceCents']==8000
    constraints=case[2].load_snapshot(case[1]).constraints
    assert any(row.get('status')=='active' and row.get('value')==8000 for row in constraints)
    assert '停车' in events[-1]['payload']['message'] and '未核验' in events[-1]['payload']['message']


def test_classification_context_failure_can_retry_without_becoming_out_of_scope(repository):
    """初次上下文故障不能把未知意图固化为范围外；来源恢复后必须重新走原分类入口。"""
    from conversation.session import ContextUnavailable
    case=engine_case(repository,'coupon',output());original=case[0].classifier
    class Unavailable:
        """仅第一轮模拟必需上下文读取失败，故障恢复仍使用真实状态机。"""
        def decide(self,*args,**kwargs):
            """不返回伪造意图，要求引擎保留待分类状态。"""
            raise ContextUnavailable('合成来源暂不可用')
    case[0].classifier=Unavailable();first=run(case,'查询')
    assert first[-1]['kind']=='input_required' and not case[4].calls
    case[0].classifier=original;case[0].tools=ReadTools();second=run(case,'查询',2)
    assert second[-1]['kind']=='run_completed' and case[3].load('run-current')['intent']=='coupon'
    assert [row[0] for row in case[0].tools.calls]==['query_coupon']


def test_invalid_tool_response_stops_before_preparation(repository):
    """真实响应不符合工具Schema时不能继续准备或发布成功，缺失事实须使本轮执行停止。"""
    case=engine_case(repository,'group_buy_order',output('purchase',slots={'dealId':DEAL_ID}))
    class InvalidTools(ReadTools):
        """只替代边界响应为无效结构，不让错误被公开投影日志吞掉。"""
        async def invoke(self,name,payload,request,task_id,action_version=1):
            """无效套餐不应被用于后续报价。"""
            self.calls.append((name,payload,request.run_id,task_id));return {'deal':{'publicId':DEAL_ID}}
    case[0].tools=InvalidTools();events=run(case,'查询 '+DEAL_ID)
    assert [row[0] for row in case[0].tools.calls]==['get_deal_detail']
    assert events[-1]['kind']=='error' and case[3].load('run-current')['contextFault'] is True


def test_comparison_uses_one_budgeted_reply_without_slot_model(repository):
    """可信套餐比较只有一次有预算的回复调用；不额外抽交易槽，也不漏计公开比较资料。"""
    from tests.test_compare_context import facts
    case=engine_case(repository,'deal_recommendation',output())
    events=run(case,'查询',comparisonDeals=facts())
    assert events[-1]['kind']=='run_completed' and not case[4].calls and len(case[5].calls)==1
    messages,parameters=case[5].calls[0]
    assert parameters['max_tokens']==200 and all(row['title'] in str(messages) for row in facts())


def test_purchase_and_payment_require_two_current_confirmations(repository):
    """购买与支付分别确认，第一次只建单；原检查点恢复不重复报价或创建订单。"""
    from tests.test_purchase_workflow import PurchaseTools
    case=engine_case(repository,'group_buy_order',output('purchase',slots={'dealId':DEAL_ID,'quantity':2}))
    class CompletePurchaseTools(PurchaseTools):
        """补齐旧购买替身未声明的必需金额字段，不放宽当前真实响应Schema。"""
        async def invoke(self,name,payload,request,task_id,action_version=1):
            """当前账本会验证全响应，原测试未经过该边界的旧替身不能直接复用。"""
            result=await super().invoke(name,payload,request,task_id,action_version)
            if name=='create_purchase_quote':result.update(subtotalCents=11300,discountCents=0)
            return result
    case[0].tools=CompletePurchaseTools()
    first=run(case,'查询 '+DEAL_ID+' 购买2份')
    assert first[-1]['kind']=='confirmation_required' and [row[0] for row in case[0].tools.calls]==['get_deal_detail','create_purchase_quote']
    second=run(case,'确认下单',2,confirmationAccepted=True)
    assert second[-1]['kind']=='confirmation_required' and second[-1]['payload']['summary']['action']=='pay_mock_order'
    assert sum(row[0]=='pay_mock_order' for row in case[0].tools.calls)==0
    third=run(case,'确认支付',3,confirmationAccepted=True)
    assert third[-1]['kind']=='run_completed'
    assert [row[0] for row in case[0].tools.calls]==['get_deal_detail','create_purchase_quote','create_group_buy_order','pay_mock_order']


def test_composite_second_preparation_has_own_phase_and_fresh_confirmation(repository):
    """同一复合目标内依次退款两张券，旧确认不能提交第二券，两个动作版本须分开。"""
    from dag.models import DAGGoal,DAGTask,DAGPlan
    case=engine_case(repository,'composite',output())
    class Planner:
        """同一目标的第二个退款明确依赖第一次提交，用于验证节点阶段而非全局旧确认阶段。"""
        async def plan(self,request,feedback=()):
            """只生成合成目标，实际授权链/目标门控/执行仍使用生产代码。"""
            # 两个动作属于同一个原始退款目标，允许第二个动作依赖第一个动作完成；生产门禁仍会
            # 拒绝两个不相交目标之间互借依赖、对象或确认凭证。
            goal='g1';source='申请退款 fixture-voucher-1 原因行程变化；申请退款 fixture-voucher-2 原因行程变化'
            goals=[DAGGoal(goal,'依次申请两张券退款',source,'planned','refund_after_sale','prepare_refund')];tasks=[]
            for index in (1,2):
                read=f'read{index}';prepare=f'prepare{index}';submit=f'submit{index}';voucher=f'fixture-voucher-{index}'
                tasks.extend((DAGTask(read,'refund_after_sale','list_user_vouchers',{},('submit1',) if index==2 else (),goal_ids=(goal,)),
                    DAGTask(prepare,'refund_after_sale','prepare_refund',{'voucherId':voucher},(read,),goal_ids=(goal,)),
                    DAGTask(submit,'refund_after_sale','request_refund',{'voucherId':f'${{{prepare}.voucherId}}',
                        'reason':'行程变化','confirmationGrantId':f'${{{prepare}.confirmationGrantId}}'},(prepare,),True,(goal,))))
            return DAGPlan('plan-two-refunds','synthetic-test','context-r1',tuple(tasks),tuple(goals))
    case[0].planner=Planner()
    assert run(case,'申请退款 fixture-voucher-1 原因行程变化；申请退款 fixture-voucher-2 原因行程变化')[-1]['kind']=='confirmation_required'
    second=run(case,'确认退款',2,confirmationAccepted=True)
    assert second[-1]['kind']=='confirmation_required' and case[3].load('run-current')['actionVersion']==2
    assert sum(row[0]=='request_refund' for row in case[4].calls)==1
    third=run(case,'确认退款',3,confirmationAccepted=True)
    assert third[-1]['kind']=='run_completed' and sum(row[0]=='request_refund' for row in case[4].calls)==2


@pytest.mark.parametrize('confirmation',['确认购买','确认下单'])
def test_composite_purchase_payment_restores_each_confirmed_node(repository,confirmation):
    """复合购买按原授权链两次确认，详情节点可复用，支付不能借购买目的或旧确认直接执行。"""
    from dag.models import DAGGoal,DAGTask,DAGPlan
    from tests.test_purchase_workflow import PurchaseTools
    case=engine_case(repository,'composite',output())
    class Planner:
        """用户明确购买并支付以及查优惠券，逐目标工具对应原文。"""
        async def plan(self,request,feedback=()):
            """不伪造报价和支付凭证，写参数只能引用真实前置结果。"""
            goals=(DAGGoal('buy','购买并支付',f'购买 {DEAL_ID} 2份并模拟支付','planned','group_buy_order','purchase'),
                DAGGoal('coupon','查优惠券','查询优惠券','planned','coupon','query'))
            tasks=(DAGTask('detail','group_buy_order','get_deal_detail',{'dealId':DEAL_ID},goal_ids=('buy',)),
                DAGTask('quote','group_buy_order','create_purchase_quote',{'dealId':DEAL_ID,'quantity':2},('detail',),goal_ids=('buy',)),
                DAGTask('create','group_buy_order','create_group_buy_order',{'quoteId':'${quote.quoteId}','confirmationGrantId':'${quote.confirmationGrantId}'},('quote',),True,('buy',)),
                DAGTask('pay','group_buy_order','pay_mock_order',{'orderId':'${create.orderId}','confirmationGrantId':'${create.paymentConfirmationGrantId}'},('create',),True,('buy',)),
                DAGTask('coupons','coupon','query_coupon',{},goal_ids=('coupon',)))
            return DAGPlan('plan-buy-pay','synthetic-test','context-r1',tasks,goals)
    class CompleteTools(PurchaseTools):
        """完整Schema响应，所有动作均为合成边界，不代表真实Spring验收。"""
        async def invoke(self,name,payload,request,task_id,action_version=1):
            """优惠券支路只读；金额字段与原报价一致。"""
            if name=='query_coupon':self.calls.append((name,payload,request.run_id,action_version));return {'coupons':[]}
            value=await super().invoke(name,payload,request,task_id,action_version)
            if name=='create_purchase_quote':value.update(quantity=payload['quantity'],totalCents=5650*payload['quantity'],
                subtotalCents=5650*payload['quantity'],discountCents=0)
            return value
    case[0].planner=Planner();case[0].tools=CompleteTools()
    first=run(case,f'购买 {DEAL_ID} 2份并模拟支付；查询优惠券')
    assert first[-1]['kind']=='confirmation_required'
    # 兼容已有内部用语及真实Spring网关的确认下单；两者均须有效确认布尔与原动作版本。
    second=run(case,confirmation,2,confirmationAccepted=True)
    assert second[-1]['kind']=='confirmation_required' and not any(row[0]=='pay_mock_order' for row in case[0].tools.calls)
    third=run(case,'确认支付',3,confirmationAccepted=True)
    assert third[-1]['kind']=='run_completed'
    assert sorted(row[0] for row in case[0].tools.calls)==['create_group_buy_order','create_purchase_quote','get_deal_detail','pay_mock_order','query_coupon']


def test_first_explicit_id_waits_for_backend_verification_without_becoming_known_fact(repository):
    """模型重复把首次明确ID放进限制时，继续真实详情核验；不能先把该ID写成已知对象。"""
    from tests.test_purchase_workflow import PurchaseTools
    query='购买 '+DEAL_ID+' 2份';start=query.index(DEAL_ID)
    candidate=dict(field='deal_id',value=DEAL_ID,operation='set',scope='current_run',raw=DEAL_ID,
        start=start,end=start+len(DEAL_ID),confidence=1.)
    case=engine_case(repository,'group_buy_order',output('purchase',purpose_evidence='购买',
        slots={'dealId':DEAL_ID,'quantity':2},candidates=[candidate]))
    class CompletePurchaseTools(PurchaseTools):
        """保持完整合法工具Schema，使测试只检验上下文边界，不因旧替身缺字段失败。"""
        async def invoke(self,name,payload,request,task_id,action_version=1):
            """补齐报价必需金额字段，仍由真实状态机核验输出。"""
            value=await super().invoke(name,payload,request,task_id,action_version)
            if name=='create_purchase_quote':value.update(subtotalCents=11300,discountCents=0)
            return value
    case[0].tools=CompletePurchaseTools()
    events=run(case,query)
    assert events[-1]['kind']=='confirmation_required','首次明确ID应先由详情工具核验而非被当作限制歧义'
    assert [row[0] for row in case[0].tools.calls]==['get_deal_detail','create_purchase_quote']
    rows=case[2].load_snapshot(case[1]).constraints
    assert not any(row.get('field')=='deal_id' and row.get('status')=='active' for row in rows)


def test_unverified_candidate_cannot_bypass_explicit_slot_or_replace_known_object(repository):
    """只有首次原文ID与已校验槽位相同才可延后查证；孤立ID限制仍追问且零工具。"""
    query='购买 '+DEAL_ID+' 2份';start=query.index(DEAL_ID)
    candidate=dict(field='deal_id',value=DEAL_ID,operation='set',scope='current_run',raw=DEAL_ID,
        start=start,end=start+len(DEAL_ID),confidence=1.)
    case=engine_case(repository,'group_buy_order',output('purchase',purpose_evidence='购买',candidates=[candidate]))
    events=run(case,query)
    assert events[-1]['kind']=='input_required' and case[4].calls==[]


def test_explicit_quantity_slot_is_retained_even_when_model_omits_extra_candidates(repository):
    """已校验购买份数也是已知限制；模型仅返回槽位时仍须留下原句、真实来源和事实ID供后续纠正。"""
    from tests.test_purchase_workflow import PurchaseTools
    query='购买 '+DEAL_ID+' 2份'
    case=engine_case(repository,'group_buy_order',output('purchase',purpose_evidence='购买',slots={'dealId':DEAL_ID,'quantity':2}))
    class CompleteTools(PurchaseTools):
        """完整合成报价保持Schema有效，本例只判断限制持久化，不能当在线模型证据。"""
        async def invoke(self,name,payload,request,task_id,action_version=1):
            """调用原购买替身并补齐报价金额字段。"""
            value=await super().invoke(name,payload,request,task_id,action_version)
            if name=='create_purchase_quote':value.update(subtotalCents=11300,discountCents=0)
            return value
    case[0].tools=CompleteTools()
    assert run(case,query)[-1]['kind']=='confirmation_required'
    facts=[row for row in case[2].load_snapshot(case[1]).constraints if row.get('field')=='quantity' and row.get('status')=='active']
    assert len(facts)==1,'已校验的购买数量不能因为模型省略候选而从上下文丢失'
    assert facts[0]['value']==2 and facts[0]['source_refs']==['source-1:0'] and facts[0]['source_text']==query
    # 已有唯一数量事实时，完整明确的份数修订无需让模型重猜目的、ID或旧fact_id。
    calls=len(case[5].calls)
    changed=run(case,'数量改为1份',2)
    assert changed[-1]['kind']=='confirmation_required','明确数量修订必须重报价，不能遗失原购买对象'
    assert len(case[5].calls)==calls,'明确同任务份数修订不应重新请求类内解释模型'
    current=case[2].load_snapshot(case[1]).constraints
    assert len([row for row in current if row.get('field')=='quantity' and row.get('status')=='active' and row.get('value')==1])==1
    assert any(row.get('fact_id')==facts[0]['fact_id'] and row.get('status')=='superseded' for row in current)


@pytest.mark.parametrize('query,changes,facts',[
    ('数量改为2人',{},1),('数量改为101份',{},1),('数量改为0份',{},1),('数量改为-1份',{},1),
    ('数量改为2份，另外支付',{},1),('数量改为2份',{'intent':'composite'},1),
    ('数量改为2份',{'phase':'initial'},1),('数量改为2份',{'contextPurpose':'pay'},1),
    ('数量改为2份',{},0),('数量改为2份',{},2),('数量改为2份',{'slots':{'quantity':3}},1)])
def test_explicit_quantity_correction_requires_one_matching_active_purchase(query,changes,facts):
    """完整文案、合法份数、当前购买确认点和唯一原事实缺一不可，不能把新目标或人数当修订。"""
    from types import SimpleNamespace
    state=dict(intent='group_buy_order',contextPurpose='purchase',phase='confirmation',slots={'quantity':1},**{})
    state.update(changes)
    rows=[dict(field='quantity',status='active',scope='current_run',goal_ref=None,value=1,fact_id='fact-'+str(i)) for i in range(facts)]
    session=SimpleNamespace(facts=lambda intent:{'constraints':rows})
    assert RunEngine._explicit_quantity_correction(state,query,session) is None


def test_purpose_clarification_preserves_reason_wait_and_can_resume(repository):
    """类内解释失败保持退款原因停点，澄清答案重新解释，不能把业务phase覆盖成query。"""
    case=engine_case(repository,'refund_after_sale',output('prepare_refund',slots={'voucherId':'fixture-voucher-1'}))
    assert run(case,'查询 fixture-voucher-1')[-1]['kind']=='input_required'
    assert case[3].load('run-current')['phase']=='reason'
    case[5].result=output('prepare_refund',confidence=.4)
    ambiguous=run(case,'不确定',2)
    assert ambiguous[-1]['kind']=='input_required' and case[3].load('run-current')['phase']=='reason'
    case[5].result=output('prepare_refund',slots={'reason':'行程变化'},turn_role='answer',purpose_evidence='行程变化')
    third=run(case,'行程变化',3)
    assert third[-1]['kind']=='confirmation_required' and case[3].load('run-current')['slots']['reason']=='行程变化'


def test_ungrounded_budget_is_clarified_before_recommendation(repository):
    """预算80未说明人均或总价时，不采用模型猜测口径，也不忽略条件后报推荐完成。"""
    candidate={'field':'budget_per_person_cents','value':8000,'raw':'预算80','start':3,'end':7,
        'operation':'set','scope':'current_run','confidence':.99,'goal_ref':None,'supersedes':None}
    case=engine_case(repository,'store_recommendation',output(candidates=[candidate]));case[0].tools=ReadTools()
    result=run(case,'查询 预算80')
    assert result[-1]['kind']=='input_required' and case[0].tools.calls==[]


def test_exact_greeting_needs_no_context_supplier_even_when_ledger_unavailable(repository):
    """确定性问候无需模型或对象证据，派生账本故障不能强迫读取供应器或伪装业务成功。"""
    case=engine_case(repository,'greeting',output())
    class LocalGreeting:
        """表示原入口已通过审核整句命中，不模拟任何额外路由规则。"""
        def decide(self,query,trace_id,context_supplier=None):
            """整句命中不会调用供应器。"""
            return ModelDecision('greeting',1,{'greeting':1})
    class UnavailableLedger:
        """派生历史故障只影响采集，不代表业务写检查点故障。"""
        def load_snapshot(self,*args):
            """每次读失败，用于验证问候常量回复不依赖对象上下文。"""
            raise RuntimeError('合成账本故障')
    case[0].classifier=LocalGreeting();case[0].conversation_store=UnavailableLedger()
    result=run(case,'你好')
    assert result[-1]['kind']=='run_completed' and result[-1]['payload']['message']=='你好，我是饭搭子助手。'
    assert case[4].calls==[] and case[5].calls==[]


def test_composite_correction_with_old_confirmation_cannot_submit_original_plan(repository):
    """复合计划修订不属于本期自动重规划；纠正文本夹带旧确认时必须暂停，不能提交旧内容。"""
    from dag.models import DAGGoal,DAGTask,DAGPlan
    case=engine_case(repository,'composite',output())
    class Planner:
        """原图只有一个待写目标和一个只读目标，不接受端上替换计划。"""
        async def plan(self,request,feedback=()):
            """原原因保留来源，恢复时不把改写指令当作确认。"""
            goals=(DAGGoal('refund','退款','申请退款 fixture-voucher-1 原因行程变化','planned','refund_after_sale','prepare_refund'),
                DAGGoal('coupon','优惠券','查询优惠券','planned','coupon','query'))
            tasks=(DAGTask('read','refund_after_sale','list_user_vouchers',{},goal_ids=('refund',)),
                DAGTask('prepare','refund_after_sale','prepare_refund',{'voucherId':'fixture-voucher-1'},('read',),goal_ids=('refund',)),
                DAGTask('submit','refund_after_sale','request_refund',{'voucherId':'${prepare.voucherId}','reason':'行程变化',
                    'confirmationGrantId':'${prepare.confirmationGrantId}'},('prepare',),True,('refund',)),
                DAGTask('coupon','coupon','query_coupon',{},goal_ids=('coupon',)))
            return DAGPlan('plan-correct','synthetic-test','context-r1',tasks,goals)
    class CompositeTools(Tools):
        """仅补优惠券只读返回，不把模型计划当真实执行记录。"""
        async def invoke(self,name,payload,request,task_id,action_version=1):
            """其他路径使用完整Schema响应并记录实际调用。"""
            if name=='query_coupon':self.calls.append((name,payload,request.run_id,task_id));return {'coupons':[]}
            return await super().invoke(name,payload,request,task_id,action_version)
    case[0].planner=Planner();case[0].tools=CompositeTools()
    assert run(case,'申请退款 fixture-voucher-1 原因行程变化；查询优惠券')[-1]['kind']=='confirmation_required'
    result=run(case,'原因改成不想去了',2,confirmationAccepted=True)
    assert result[-1]['kind']=='input_required' and not any(row[0]=='request_refund' for row in case[0].tools.calls)
