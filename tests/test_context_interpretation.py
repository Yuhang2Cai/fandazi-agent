"""CC-09 类内解释测试：原句、页面和绑定分离，目的不明时不准备或提交。"""
import asyncio
import json
from types import SimpleNamespace
import pytest
from service.providers import ModelExtractor
from tests.test_context_session import settings
from tests.test_coreference_rules import snapshot
from conversation.session import ContextSession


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


def test_page_never_overwrites_language_object():
    """语言明确 store-b 与页面 store-a 冲突，必须追问且不静默覆盖。"""
    model=Model(output(slots={'storeId':'store-b'}))
    result=interpret(model,'查询 store-b','store_info',{'selectedStoreId':'store-a'})
    assert result['status']=='conflict' and result['slots']=={} and len(model.calls)==1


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
