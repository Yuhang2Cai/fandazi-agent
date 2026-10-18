"""同任务选择跟进的已知范围：真实原文和成对成功读取证明，不能借另任务或多范围猜默认。"""
import pytest
from conversation.models import ConversationScope,ConversationEvent,ContextSnapshot
from conversation.session import ContextSession
from conversation.interpretation import validate_interpretation
from tests.test_context_session import settings


def selection_session(fault=None,text='每份150元以内',prior_budget=None):
    """构造公开合成历史；可选旧预算用于验证同一任务内的明确纠正语义。"""
    def event(source,seq,kind,body,run='old'):
        return ConversationEvent(source_id=source,turn_seq=1 if run=='old' else 2,event_seq=seq,run_id=run,trace_id='trace',kind=kind,body=body)
    events=[event('original',0,'user',{'text':'查询门店store-a的团购套餐'}),
        event('original',1,'tool_call',dict(intent='deal_recommendation',purpose='query',tool_name='list_deal_packages',arguments={'storeId':'store-a'})),
        event('original',2,'tool_result',dict(tool_name='list_deal_packages',validated=True,tool_call_refs=['original:1'],data={'deals':[]})),
        event('current',0,'user',{'text':text},'current')]
    if prior_budget is not None:
        # 旧预算通过真实用户/限制事件重放产生；测试不直接注入投影结果，避免绕过生产事实校验。
        prior_text=f'每份{prior_budget // 100}元以内'
        prior_events=[event('prior-budget',0,'user',{'text':prior_text},'current'),
            event('prior-budget',1,'constraint',{'candidate':dict(field='budget_per_deal_cents',value=prior_budget,
                raw=prior_text,start=0,end=len(prior_text),operation='set',scope='current_run',confidence=1.0)},'current')]
        events[-1:-1]=prior_events
    gap=False;allowed={'old','current'}
    if fault=='foreign':allowed={'current'}
    elif fault=='failed':events[2]=events[2].model_copy(update={'body':{**events[2].body,'validated':False}})
    elif fault=='missing_call':events[2]=events[2].model_copy(update={'body':{**events[2].body,'tool_call_refs':['missing:1']}})
    elif fault=='no_explicit':events[0]=events[0].model_copy(update={'body':{'text':'推荐套餐'}})
    elif fault=='source_gap':gap=True
    elif fault=='excluded':
        events.append(event('exclude',0,'user',{'text':'不要store-a'},'current'))
        events.append(event('exclude',1,'constraint',{'candidate':dict(field='excluded_entity',value='store-a',raw='store-a',start=2,end=9,operation='set',scope='current_run',confidence=1.0)},'current'))
    elif fault=='multiple':
        events.extend([event('second',0,'user',{'text':'查询门店store-b的团购套餐'}),
            event('second',1,'tool_call',dict(intent='deal_recommendation',purpose='query',tool_name='list_deal_packages',arguments={'storeId':'store-b'})),
            event('second',2,'tool_result',dict(tool_name='list_deal_packages',validated=True,tool_call_refs=['second:1'],data={'deals':[]}))])
    elif fault=='explicit_new':events[3]=events[3].model_copy(update={'body':{'text':'查询门店704b0b20-bb99-43b8-85f2-214a79fb13d7的套餐'}})
    snapshot=ContextSnapshot(scope=ConversationScope(user_id='synthetic',session_id='session',epoch='epoch'),version=8,
        events=tuple(events),source_gap=gap)
    resolution=dict(status='not_needed',bindings=[],mentions=[],candidates=[],clarification=None,contextVersion=8,resolverVersion='synthetic',reasonCode='no_reference')
    return ContextSession(snapshot,'current',settings(window_tokens=64000),current_source_id='current',resolution=resolution,task_run_ids=allowed)


def test_same_task_filter_retains_original_explicit_successful_query_scope():
    """防止真实S21丢门店范围；只沿用原文/成对查询证明，不需模型复制历史ID。"""
    session=selection_session()
    bindings=(session.resolution or {}).get('bindings',[])
    assert len(bindings)==1 and bindings[0]['resource_id']=='store-a','同任务筛选丢失已知门店范围'
    value=dict(purpose='query',purpose_evidence='每份150元以内',confidence=1.0,turn_role='correction',slots={},candidates=[],capability_gap=False,unsupported_conditions=[])
    result=validate_interpretation(value,'每份150元以内',{},'deal_recommendation',session)
    assert result['status']=='ready' and result['slots']['storeId']=='store-a'
    assert result['objects'][0]['provenance']=='user_explicit','读取过套餐不等于已核验完整门店详情'


@pytest.mark.parametrize('fault',['foreign','failed','missing_call','no_explicit','source_gap','multiple','excluded','explicit_new'])
def test_uncertain_or_changed_scope_never_inherits_an_object(fault):
    """缺源、跨任务、多门店、排除或本轮明确换对象，均不能自动续用旧范围。"""
    assert (selection_session(fault).resolution or {}).get('bindings',[])==[]


def test_legacy_session_does_not_gain_task_followup_scope():
    """旧2.1没有服务端task绑定，继续保持原指代规则；不开新的隐式继承。"""
    task=selection_session()
    legacy=ContextSession(task.snapshot,'current',settings(),current_source_id='current',resolution=dict(status='not_needed',bindings=[]))
    assert legacy.resolution['bindings']==[]


def purchase_selection_session(text='购买这个套餐，数量1份', *, verified=True):
    """构造 Spring 已核展示引用对应的当前套餐绑定；不包含价格、确认或执行授权。"""
    event=ConversationEvent(source_id='current',turn_seq=1,event_seq=0,run_id='current',trace_id='trace',kind='user',body={'text':text})
    snapshot=ContextSnapshot(scope=ConversationScope(user_id='synthetic',session_id='session',epoch='epoch'),version=1,events=(event,))
    bindings=[]
    if verified:
        start=text.index('这个套餐');end=start+len('这个套餐')
        bindings=[dict(mention='这个套餐',start=start,end=end,entity_key='deal:deal-1',resource_type='deal',
            resource_id='deal-1',source_refs=['presentation-source'],goal_ref=None,excluded=False)]
    resolution=dict(status='resolved' if verified else 'missing',bindings=bindings,mentions=[],candidates=[],clarification=None,
        contextVersion=1,resolverVersion='synthetic',reasonCode='verified_selection' if verified else 'missing_selection')
    return ContextSession(snapshot,'current',settings(window_tokens=64000),current_source_id='current',resolution=resolution,
        task_run_ids=frozenset({'current'}))


def task_query_session(text):
    """构造只有本轮可信原文的2.2任务会话，用于验证类内只读目的不会借历史生成对象。"""
    event=ConversationEvent(source_id='current',turn_seq=1,event_seq=0,run_id='current',trace_id='trace',kind='user',body={'text':text})
    snapshot=ContextSnapshot(scope=ConversationScope(user_id='synthetic',session_id='session',epoch='epoch'),version=1,events=(event,))
    resolution=dict(status='not_needed',bindings=[],mentions=[],candidates=[],clarification=None,
        contextVersion=1,resolverVersion='synthetic',reasonCode='no_reference')
    return ContextSession(snapshot,'current',settings(window_tokens=64000),current_source_id='current',resolution=resolution,
        task_run_ids=frozenset({'current'}))


def test_exact_selected_deal_purchase_uses_verified_binding_without_slot_model():
    """已核套餐加完整数量是确定购买准备，不能因抽槽模型超时丢失待确认状态。"""
    import asyncio
    from service.providers import ModelExtractor
    from tests.test_context_interpretation import Model,output
    text='购买这个套餐，数量1份'
    model=Model(output('purchase',purpose_evidence=text,slots={'quantity':1}))
    async def invoke(wire):
        """若确定路径未命中则记录模型调用，使红测由业务断言失败。"""
        response=await model.ainvoke(wire['messages'],**{key:value for key,value in wire.items() if key!='messages'})
        return response.content
    result=asyncio.run(ModelExtractor(model,task_model_invoke=invoke).interpret(
        text,{},'group_buy_order',purchase_selection_session(text)))
    assert result['status']=='ready' and result['purpose']=='purchase' and model.calls==[]
    assert result['slots']=={'quantity':1,'dealId':'deal-1'}
    assert result['objects'][0]['resource_id']=='deal-1'


@pytest.mark.parametrize('text,verified',[('购买这个套餐，数量1份，顺便支付',True),('购买这个套餐，数量100份',True),
    ('购买这个套餐，数量1份',False)])
def test_uncertain_selected_deal_purchase_keeps_slot_model_validation(text,verified):
    """附加写动作、越界数量或缺少已核绑定时仍走严格模型，不能扩大确定路径。"""
    import asyncio
    from service.providers import ModelExtractor
    from tests.test_context_interpretation import Model,output
    model=Model(output('purchase',purpose_evidence=text,slots={}))
    async def invoke(wire):
        """使用合成响应证明未命中分支，不调用在线模型。"""
        response=await model.ainvoke(wire['messages'],**{key:value for key,value in wire.items() if key!='messages'})
        return response.content
    asyncio.run(ModelExtractor(model,task_model_invoke=invoke).interpret(
        text,{},'group_buy_order',purchase_selection_session(text,verified=verified)))
    assert len(model.calls)==1


@pytest.mark.parametrize('intent,text',[('complaint','继续刚才的话题，查询我的团购投诉结果。'),
    ('complaint','查看我之前提交的团购投诉状态'),('complaint','查一下投诉处理进度'),
    ('refund_after_sale','查询我的团购退款申请进度'),('refund_after_sale','帮我查看团购退款处理状态'),
    ('refund_after_sale','查一下退款结果。'),
    ('refund_after_sale','保留已经完成的结果，这次只需要帮我查看团购退款处理到哪一步。')])
def test_exact_after_sale_status_query_uses_read_only_purpose_without_model(intent,text):
    """已确定售后意图下的完整状态查询只固定只读目的，避免外部模型超时把能力边界错误变成任务失败。"""
    import asyncio
    from service.providers import ModelExtractor
    from tests.test_context_interpretation import Model,output
    model=Model(output('prepare_complaint' if intent=='complaint' else 'prepare_refund',purpose_evidence=text))
    async def invoke(wire):
        """确定语法未命中时记录模型调用，红测据此暴露只读目的仍依赖外部服务。"""
        response=await model.ainvoke(wire['messages'],**{key:value for key,value in wire.items() if key!='messages'})
        return response.content
    result=asyncio.run(ModelExtractor(model,task_model_invoke=invoke).interpret(
        text,{},intent,task_query_session(text)))
    assert result['status']=='ready' and result['purpose']=='query' and model.calls==[]
    assert result['slots']=={} and result['objects']==[] and result['candidates']==[]


@pytest.mark.parametrize('intent,text',[('complaint','提交这份投诉'),('complaint','查询投诉结果后直接提交新投诉'),
    ('refund_after_sale','申请团购退款'),('refund_after_sale','查询退款状态并立即申请退款')])
def test_after_sale_write_or_mixed_request_keeps_strict_model_validation(intent,text):
    """提交、申请或读写混合表达不得命中只读快捷路径，确认和写工具授权继续由严格模型及服务端控制。"""
    import asyncio
    from service.providers import ModelExtractor
    from tests.test_context_interpretation import Model,output
    purpose='prepare_complaint' if intent=='complaint' else 'prepare_refund'
    model=Model(output(purpose,purpose_evidence=text))
    async def invoke(wire):
        """使用合成响应证明非只读表达仍实际进入既有模型解释路径。"""
        response=await model.ainvoke(wire['messages'],**{key:value for key,value in wire.items() if key!='messages'})
        return response.content
    asyncio.run(ModelExtractor(model,task_model_invoke=invoke).interpret(text,{},intent,task_query_session(text)))
    assert len(model.calls)==1


@pytest.mark.parametrize('text,cents',[('每份150元以内',15000),('每份150.50元以内',15050),('每份0.5元以内',50),('每份999.99元以内',99999),
    ('每份套餐的预算控制在200元以内',20000),('每套套餐预算上限是180元',18000),('每份200元以内。',20000),
    ('套餐单份预算不超过两百元。',20000),('单套价格最多花一千零五十元',105000)])
def test_exact_per_deal_budget_uses_fixed_field_and_raw_span_without_model(text,cents):
    """已知选择范围的整句金额、常见单位次序和中文整数仍确定解析，防止字符位置依赖模型猜测。"""
    import asyncio
    from service.providers import ModelExtractor
    from tests.test_context_interpretation import Model,output
    from conversation.facts import validate_candidate
    model=Model(output(purpose_evidence=text,slots={'storeId':'invented'}))
    session=selection_session(text=text)
    async def invoke(wire):
        """未命中时显式走组件传输，红测由字段行为断言失败而不是缺少生产网络配置。"""
        response=await model.ainvoke(wire['messages'],**{key:value for key,value in wire.items() if key!='messages'})
        return response.content
    result=asyncio.run(ModelExtractor(model,task_model_invoke=invoke).interpret(text,{},'deal_recommendation',session))
    assert result['status']=='ready' and model.calls==[],'明确同任务每份预算仍交模型计算原文下标'
    assert result['slots']['storeId']=='store-a' and result['purpose']=='query'
    candidate=result['candidates'][0]
    fact=validate_candidate(text,candidate,'current:0',(),(),())
    assert fact['status']=='active' and fact['value']==cents and candidate['end']==len(text)


@pytest.mark.parametrize('query',['刚才那家店每天几点营业','列出刚才那家店的套餐','找一下刚才那家的评论'])
def test_task_current_store_reference_uses_verified_spring_selection(query):
    """任务入口的“刚才那家店”使用 Spring 当前选择，同时不改写核心 CC08 历史引用策略。"""
    from conversation.task_context import resolve_task_context
    from tests.test_coreference_rules import snapshot,presentation
    snap=snapshot([], [presentation()])
    selected={'presentationId':'list-a','version':1,'ordinal':1}

    result=resolve_task_context(query,snap,selected)

    assert result['status']=='resolved'
    assert [row['resource_id'] for row in result['bindings']]==['store-a']


@pytest.mark.parametrize('query',['不要刚才那家店，换一家','刚才那家店和另一家比较','刚才那家店不是我要的'])
def test_task_current_store_adapter_does_not_override_exclusion_or_multiple_references(query):
    """否定、比较和多引用继续沿核心规则澄清，页面选择不能覆盖用户的离开当前对象要求。"""
    from conversation.task_context import resolve_task_context
    from tests.test_coreference_rules import snapshot,presentation
    snap=snapshot([], [presentation()])
    selected={'presentationId':'list-a','version':1,'ordinal':1}

    result=resolve_task_context(query,snap,selected)

    assert result['status'] in {'missing','ambiguous'}


@pytest.mark.parametrize('text,cents',[('预算改成每份150元以内。',15000),('把预算改为每套120.50元以下',12050),
    ('价格调整为每份99元以内',9900),('把单份预算调整为一百五十元以内。',15000)])
def test_exact_per_deal_budget_correction_replaces_the_single_current_fact(text,cents):
    """明确纠正前缀只能替换同一任务的唯一旧预算，防止模型波动丢失已知限制或产生并存冲突。"""
    import asyncio
    from service.providers import ModelExtractor
    from tests.test_context_interpretation import Model,output
    from conversation.facts import validate_candidate
    model=Model(output(purpose_evidence=text))
    session=selection_session(text=text,prior_budget=20000)
    async def invoke(wire):
        """确定语法未命中时保留模型调用记录，使红测准确暴露缺失的纠正规则。"""
        response=await model.ainvoke(wire['messages'],**{key:value for key,value in wire.items() if key!='messages'})
        return response.content
    result=asyncio.run(ModelExtractor(model,task_model_invoke=invoke).interpret(text,{},'deal_recommendation',session))
    assert result['status']=='ready' and model.calls==[]
    candidate=result['candidates'][0]
    existing=session.facts('deal_recommendation')['constraints']
    assert len(existing)==1 and candidate['operation']=='replace' and candidate['supersedes']==existing[0]['fact_id']
    fact=validate_candidate(text,candidate,'current:0',existing,(),())
    assert fact['status']=='active' and fact['value']==cents


def test_explicit_budget_correction_without_a_current_fact_keeps_model_validation():
    """缺少可回查旧事实时，“改成”不能降级为首次设置，避免把不明纠正目标静默写入当前任务。"""
    import asyncio
    from service.providers import ModelExtractor
    from tests.test_context_interpretation import Model,output
    text='预算改成每份150元以内。'
    model=Model(output(purpose_evidence=text))
    async def invoke(wire):
        """使用合成响应验证请求仍交模型和事实校验器处理，不触发本地替换快捷路径。"""
        response=await model.ainvoke(wire['messages'],**{key:value for key,value in wire.items() if key!='messages'})
        return response.content
    asyncio.run(ModelExtractor(model,task_model_invoke=invoke).interpret(
        text,{},'deal_recommendation',selection_session(text=text)))
    assert len(model.calls)==1


@pytest.mark.parametrize('text',['150元以内','人均150元以内','每份0元以内','每份150.001元以内','每份150元以上','每份150元以内，顺便购买','不要每份150元以内'])
def test_nonmatching_budget_expression_keeps_existing_model_validation(text):
    """只接受完整固定口径的正向上限，不能靠金额关键词推断意图或吞掉第二目标。"""
    import asyncio
    from service.providers import ModelExtractor
    from tests.test_context_interpretation import Model,output
    model=Model(output(purpose_evidence=text))
    async def invoke(wire):
        """仅注入2.2必需模型传输替身；仍记录完整render请求，不跳过事实校验或改动负例金标。"""
        response=await model.ainvoke(wire['messages'],**{key:value for key,value in wire.items() if key!='messages'})
        return response.content
    asyncio.run(ModelExtractor(model,task_model_invoke=invoke).interpret(text,{},'deal_recommendation',selection_session()))
    assert len(model.calls)==1
