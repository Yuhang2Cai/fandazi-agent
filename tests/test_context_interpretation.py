"""CC-09 类内解释测试：原句、页面和绑定分离，目的不明时不准备或提交。"""
import asyncio
import json
from types import SimpleNamespace
import pytest
from service.providers import ModelExtractor
from tests.test_context_session import settings
from tests.test_coreference_rules import snapshot
from conversation.session import ContextSession
from conversation.models import ConversationEvent
from conversation.interpretation import validate_interpretation


class Model:
    """仅替代远程模型，保留实际解释请求及严格解析生产代码。"""
    _default_params={'model':'synthetic-test','temperature':0,'stream':False}
    def __init__(self,result):
        """固定模型响应，记录真实预算后的入参。"""
        self.result=result;self.calls=[]
    async def ainvoke(self,messages,**kwargs):
        """返回合成结构，模型不执行任何工具。"""
        self.calls.append((messages,kwargs));return SimpleNamespace(content=json.dumps(self.result,ensure_ascii=False))


def output(purpose='query',**updates):
    """完整解释信封；缺省目的为只读，不生成私有授权字段。"""
    return {**dict(purpose=purpose,purpose_evidence='查询',confidence=0.99,turn_role='new_task',slots={},candidates=[],
                capability_gap=False,unsupported_conditions=[]),**updates}


def interpret(model,query='查询',intent='refund_after_sale',context=None):
    """进入新接口，断言接口存在后再调用，缺实现属于明确的建立步骤失败。"""
    extractor=ModelExtractor(model)
    assert hasattr(extractor,'interpret'),'CC-09 尚未提供严格类内解释入口'
    return asyncio.run(extractor.interpret(query,context or {},intent,ContextSession(snapshot([]),'run',settings(window_tokens=200000))))


@pytest.mark.parametrize('phase,named,allowed',[
    ('reason','selected-voucher',True),('reason','other-voucher',False),('initial','selected-voucher',False)])
def test_waiting_field_omits_only_same_run_repeated_object(phase,named,allowed):
    """原因回答可省去模型冗余抄写的原选券；其他券号或非字段阶段仍拒绝，不能扩大历史对象授权。"""
    query='因为临时生病不能到店，需要退还费用'
    pending=dict(run_id='run',intent='refund_after_sale',status='waiting_input',business_phase=phase,
        objects={'voucherId':'selected-voucher'},object_provenance='unverified_slots',source_refs=['old:1'])
    events=(ConversationEvent(source_id='old',turn_seq=1,event_seq=0,run_id='run',trace_id='old-trace',kind='user',body={'text':'申请退款券selected-voucher'}),
        ConversationEvent(source_id='old',turn_seq=1,event_seq=1,run_id='run',trace_id='old-trace',kind='pending',body=pending),
        ConversationEvent(source_id='new',turn_seq=2,event_seq=0,run_id='run',trace_id='new-trace',kind='user',body={'text':query}))
    session=ContextSession(snapshot([],pending=(pending,),events=events),'run',settings(window_tokens=200000),
        current_source_id='new',task_run_ids=frozenset({'run'}))
    result=validate_interpretation(output('prepare_refund',purpose_evidence=query,turn_role='answer',
        slots={'voucherId':named,'reason':query}),query,{},'refund_after_sale',session)
    if allowed:
        assert result['status']=='ready','同一字段停点的原对象冗余拷贝不应阻塞真实原因'
        assert result['slots']=={'reason':query} and result['objects']==[],'只剔除冗余提议，不把历史未核验券号变成新授权'
    else:
        assert result['status']=='invalid' and result['reasonCode']=='object_without_evidence'


def test_page_never_overwrites_language_object():
    """语言明确 store-b 与页面 store-a 冲突，必须追问且不静默覆盖。"""
    model=Model(output(slots={'storeId':'store-b'}))
    result=interpret(model,'查询 store-b','store_info',{'selectedStoreId':'store-a'})
    assert result['status']=='conflict' and result['slots']=={} and len(model.calls)==1


@pytest.mark.parametrize('named,quantity,status,allowed',[
    ('selected-deal',2,'waiting_confirmation',True),
    ('other-deal',2,'waiting_confirmation',False),
    ('selected-deal',None,'waiting_confirmation',False),
    ('selected-deal',2,'succeeded',False)])
def test_purchase_quantity_revision_omits_only_original_pending_deal(named,quantity,status,allowed):
    """待购买确认改份数可忽略模型重复原套餐；不能借无数量、其他套餐或已完成任务扩展对象来源。"""
    query='购买数量改成2份'
    pending=dict(run_id='run',intent='group_buy_order',status=status,business_phase='confirmation',
        objects={'dealId':'selected-deal'},object_provenance='unverified_slots',source_refs=['old:1'])
    events=(ConversationEvent(source_id='old',turn_seq=1,event_seq=0,run_id='run',trace_id='old-trace',kind='user',body={'text':'购买套餐selected-deal，数量1份'}),
        ConversationEvent(source_id='old',turn_seq=1,event_seq=1,run_id='run',trace_id='old-trace',kind='pending',body=pending),
        ConversationEvent(source_id='new',turn_seq=2,event_seq=0,run_id='run',trace_id='new-trace',kind='user',body={'text':query}))
    session=ContextSession(snapshot([],pending=(pending,),events=events),'run',settings(window_tokens=200000),
        current_source_id='new',task_run_ids=frozenset({'run'}))
    slots={'dealId':named}
    if quantity is not None:slots['quantity']=quantity
    result=validate_interpretation(output('purchase',purpose_evidence=query,turn_role='correction',slots=slots),query,{},'group_buy_order',session)
    if allowed:
        assert result['status']=='ready','原套餐冗余提议不应阻塞真实份数修订'
        assert result['slots']=={'quantity':2} and result['objects']==[],'只剔除冗余对象，不创建新对象或确认授权'
    else:
        assert result['status']=='invalid' and result['reasonCode']=='object_without_evidence'


def test_explicit_object_and_page_are_separate_evidence():
    """页面可作为只读核验来源，但模型凭空新增 ID 不能进入槽位。"""
    result=interpret(Model(output(slots={'storeId':'invented'})),'查询','store_info')
    assert result['status']=='invalid' and result['slots']=={}
    result=interpret(Model(output()),'查询','store_info',{'selectedStoreId':'store-a'})
    assert result['slots']['storeId']=='store-a' and result['objects'][0]['provenance']=='user_explicit'


@pytest.mark.parametrize('change',[{'purpose':'prepare_refund','purpose_evidence':'历史申请'},
    {'purpose':'prepare_complaint'},{'confidence':0.4},{'confirmationAccepted':True},{'purpose':None}])
def test_illegal_or_ungrounded_purpose_stops(change):
    """类外目的、原文不存在的证据、低信号和授权注入均不产生可执行解释。"""
    value=output();value.update(change)
    result=interpret(Model(value))
    assert result['status']=='invalid' and result['purpose'] is None and result['slots']=={}


def test_query_purpose_keeps_refund_read_only_and_calls_once():
    """退款进度同一级退款标签，类内 query 必须保持只读，不能沿历史写目的执行。"""
    model=Model(output())
    result=interpret(model)
    assert result['status']=='ready' and result['purpose']=='query' and len(model.calls)==1
    assert model.calls[0][1]['max_tokens']==200


def test_party_size_cannot_become_purchase_quantity():
    """三个人只是用餐人数，模型不能把它升级为购买三份；有明确三份的对照仍可通过。"""
    value=output('purchase',slots={'quantity':3},purpose_evidence='购买')
    assert interpret(Model(value),'购买，三个人','group_buy_order')['status']=='invalid'
    assert interpret(Model(value),'购买三份','group_buy_order')['slots']['quantity']==3


@pytest.mark.parametrize('query,value,valid',[
    ('每份套餐的预算控制在200元以内',20000,True),
    ('每份套餐预算上限是250元',25000,True),
    ('每份套餐价格要低于220元',22000,True),
    ('每份套餐最多花160元',16000,True),
    ('每份套餐的预算控制在200元以内',200,False),
    ('每份套餐200元，总预算500元',50000,False),
    ('套餐总预算200元',20000,False)])
def test_natural_per_deal_budget_requires_same_clause_unit_and_value(query,value,valid):
    """自然每份金额接收有限连接词，但不能把其他口径金额或元分误值当作同一限制。"""
    from conversation.facts import validate_candidate
    candidate=dict(field='budget_per_deal_cents',value=value,raw=query,start=0,end=len(query),
        operation='set',scope='current_run',confidence=1.0)
    actual=validate_candidate(query,candidate,'source:0',[])
    assert (actual['status']=='active') is valid


@pytest.mark.parametrize('raw,cents',[('两百',20000),('一百五十',15000),('一千零五十',105000),('一万零五十',1005000)])
def test_budget_chinese_integer_parser_accepts_only_explicit_place_values(raw,cents):
    """中文金额按明确位值换算为分，覆盖百、千、万以及零占位，不能依赖模型心算。"""
    from conversation.facts import budget_amount_cents
    assert budget_amount_cents(raw)==cents


@pytest.mark.parametrize('raw',['一百五','一万五','一二十','百五','零五十','一万万'])
def test_budget_chinese_integer_parser_rejects_ambiguous_or_malformed_values(raw):
    """省略关键位值或单位顺序非法时保持未解析，防止把口语歧义静默写成错误预算。"""
    from conversation.facts import budget_amount_cents
    assert budget_amount_cents(raw) is None


@pytest.mark.parametrize('excluded',[False,True])
def test_page_cannot_override_resolved_conflict_or_reintroduce_excluded_object(excluded):
    """模型省略ID时仍核对页面和绑定；页面不能覆盖语言指代，也不能重新引入排除对象。"""
    from conversation.interpretation import validate_interpretation
    binding=dict(resource_type='store',resource_id='store-b' if not excluded else 'store-a',
        source_refs=['source-1:2'],excluded=excluded)
    session=ContextSession(snapshot([]),'run',settings(),resolution={'bindings':[binding]})
    result=validate_interpretation(output(),'查询',{'selectedStoreId':'store-a'},'store_info',session)
    assert result['status']=='conflict' and result['slots']=={}


def test_constraint_contract_names_fields_and_provides_unicode_positions():
    """真实套餐查询曾把storeId当限制且算错下标；模型请求应提供明确字段协议和逐字定位。"""
    from conversation.facts import ConstraintCandidate,INTEGER_FIELDS,TEXT_FIELDS
    schema=ConstraintCandidate.model_json_schema()
    assert set(schema['properties']['field'].get('enum',[]))==INTEGER_FIELDS|TEXT_FIELDS
    model=Model(output());query='查询🍜门店'
    interpret(model,query,'deal_recommendation')
    prompt=model.calls[0][0][0]['content']
    assert json.dumps([{'index':index,'character':character} for index,character in enumerate(query)],ensure_ascii=False) in prompt


def test_model_cannot_invent_exclusion_from_a_positive_reference():
    """“参考这家店”没有排除语义时，模型附加的 excluded_entity 候选应被丢弃而非阻塞查询。"""
    query='参考刚才选中的这家店，再推荐一家相似的川菜馆。'
    candidate=dict(field='excluded_entity',value='store-a',raw='这家店',start=7,end=10,
        operation='set',scope='current_run',confidence=1.0)
    binding=dict(resource_type='store',resource_id='store-a',source_refs=['source-1:2'],excluded=False,
        provenance='backend_verified')
    session=ContextSession(snapshot([]),'run',settings(),resolution={'status':'resolved','bindings':[binding]})

    result=validate_interpretation(output(purpose_evidence='再推荐',candidates=[candidate]),query,{},'store_recommendation',session)

    assert result['status']=='ready' and result['candidates']==[]
    assert result['objects'][0]['resource_id']=='store-a'


def test_scope_word_cannot_be_invented_as_an_excluded_entity():
    """“不要扩大范围”约束查询边界，不指向领域对象，不能被模型伪造成排除对象并触发澄清。"""
    query='只看当前账号下并且不要扩大范围，推荐一家川菜馆。'
    raw='不要扩大范围'
    candidate=dict(field='excluded_entity',value='扩大范围',raw=raw,start=query.index(raw),
        end=query.index(raw)+len(raw),operation='exclude',scope='current_run',confidence=1.0)
    session=ContextSession(snapshot([]),'run',settings(),resolution={'status':'unresolved','bindings':[]})

    result=validate_interpretation(output(purpose_evidence='推荐',candidates=[candidate]),query,{},
        'store_recommendation',session)

    assert result['status']=='ready' and result['candidates']==[]


def test_unique_category_text_recomputes_only_the_grounded_span():
    """只读品类原文和值完全相同且仅出现一次时，程序应重算半开区间，避免模型按错误字符制式造成无意义澄清。"""
    from conversation.facts import validate_candidate
    query='帮我找一家适合聚餐的川菜店，不要执行任何写入。'
    candidate=dict(field='category',value='川菜',raw='川菜',start=10,end=13,
        operation='set',scope='current_run',confidence=.95)
    session=ContextSession(snapshot([]),'run',settings(),resolution={'status':'not_needed','bindings':[]})

    result=validate_interpretation(output(purpose_evidence='帮我找',candidates=[candidate]),query,{},
        'store_recommendation',session)

    normalized=result['candidates'][0]
    assert (normalized['start'],normalized['end'])==(query.index('川菜'),query.index('川菜')+len('川菜'))
    assert validate_candidate(query,normalized,'source:0',[])['status']=='active'


@pytest.mark.parametrize('query,operation',[('川菜和川菜都可以','set'),('把品类改成川菜','replace')])
def test_ambiguous_or_corrective_category_span_is_never_recomputed(query,operation):
    """重复原文或纠正操作必须保留严格下标与目标事实要求，不能借唯一位置修复绕过歧义或 supersedes 校验。"""
    from conversation.facts import validate_candidate
    candidate=dict(field='category',value='川菜',raw='川菜',start=0,end=3,
        operation=operation,scope='current_run',confidence=.99)
    session=ContextSession(snapshot([]),'run',settings(),resolution={'status':'not_needed','bindings':[]})

    result=validate_interpretation(output(purpose_evidence=query,candidates=[candidate]),query,{},
        'store_recommendation',session)

    retained=result['candidates'][0]
    assert (retained['start'],retained['end'])==(0,3)
    assert validate_candidate(query,retained,'source:0',[])['reason']=='invalid_span'


def test_initial_object_slot_drops_the_redundant_constraint_candidate():
    """当前原文明示的套餐 ID 已进入对象槽时，重复且错位的 deal_id 候选不能阻塞购买准备。"""
    query='购买套餐deal-123，数量1份'
    candidate=dict(field='deal_id',value='deal-123',raw='deal-123',start=5,end=13,
        operation='set',scope='current_run',confidence=1.0)

    result=interpret(Model(output('purchase',purpose_evidence='购买套餐',slots={'dealId':'deal-123','quantity':1},
        candidates=[candidate])),query,'group_buy_order')

    assert result['status']=='ready' and result['slots']['dealId']=='deal-123'
    assert result['objects'][0]['resource_id']=='deal-123' and result['candidates']==[]


def test_quantity_candidate_requires_number_and_unit_in_original_span():
    """真实模型曾只选数字2而丢失份数单位；提示必须要求完整证据，校验仍拒绝裸数字。"""
    from conversation.facts import validate_candidate
    query='数量改为2份'
    candidate=dict(field='quantity',value=2,raw='2',start=4,end=5,
                   operation='set',scope='current_run',confidence=.99)
    model=Model(output('purchase',purpose_evidence='数量改为2份',turn_role='correction',
                       slots={'quantity':2},candidates=[candidate]))
    interpret(model,query,'group_buy_order')
    prompt=model.calls[0][0][0]['content']
    assert 'raw包含数值和单位' in prompt
    assert validate_candidate(query,candidate,'source:0',[])['status']=='unresolved'
    # 数字、单位和Unicode下标均来自同一原句才有效，不让提示修复成为放松结构校验。
    candidate.update(raw='2份',end=6)
    assert validate_candidate(query,candidate,'source:0',[])['status']=='active'
