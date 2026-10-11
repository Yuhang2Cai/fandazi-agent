"""CC-08 候选模型契约测试：受控输出、单次预算调用和影子隔离，预期不由模型生成。"""
import asyncio
import copy
import importlib
from pathlib import Path
import pytest
from conversation.budget import ModelBudget
from tests.test_context_budget import profile
from tests.test_coreference_rules import entity,snapshot,presentation


@pytest.fixture
def api():
    """指定模块缺失断言建立红测，避免把导入环境异常算成功的失败测试。"""
    assert Path(__file__).resolve().parents[1].joinpath('conversation/model_resolver.py').is_file(),'CC-08 尚未实现候选内模型解析'
    return importlib.import_module('conversation.model_resolver')


def response(**changes):
    """人工选择候选及原文出现序号；模型不得给任意资源ID或手算字符下标。"""
    result=dict(status='resolved',confidence=0.99,bindings=[dict(candidate_key='store:store-b',resource_type='store',
        mention='B店',mention_occurrence=1,source_refs=['source-1:2'],excluded=False,goal_ref=None)])
    return {**result,**changes}


def run(api,value=None,**options):
    """记录实际模型回调次数，使用明确的合成预算，不发网络请求。"""
    import conversation.budget as budgets
    calls=[]
    async def invoke(request):
        """模型响应为测试受控值；异常原样触发解析器降级，不自动重试。"""
        calls.append(copy.deepcopy(request))
        if isinstance(value,Exception):raise value
        if value=='timeout':await asyncio.sleep(0.05)
        return value
    defaults=dict(query='B店地址呢',snapshot=snapshot([entity(identifier='store-a'),entity(identifier='store-b')]),
        budget=ModelBudget(profile(budgets)),invoke=invoke,mode='active')
    result=asyncio.run(api.resolve_with_model(**{**defaults,**options}))
    return result,calls


def test_valid_candidate_preserves_original_span_and_source(api):
    """自由省略句由一次候选选择补足，结果只有核验身份和引用，没有价格或授权。"""
    result,calls=run(api,response())
    assert len(calls)==1 and result['status']=='resolved'
    assert result['bindings'][0]['resource_id']=='store-b' and result['bindings'][0]['mention']=='B店'
    assert result['measurement']['fits'] and not {'price','confirmationAccepted'}.intersection(result['bindings'][0])


def test_shadow_result_never_applies_model_binding(api):
    """默认影子模式仅记录建议，原始规则结果不被新增绑定覆盖。"""
    result,calls=run(api,response(),mode='shadow')
    assert len(calls)==1 and result['status']=='not_needed' and result['bindings']==[]
    assert result['shadow_result']['status']=='resolved' and result['shadow_result']['bindings'][0]['resource_id']=='store-b'


def test_shadow_transport_failure_does_not_change_rule_output(api):
    """影子调用失败也只记建议故障，不能把原本无引用的业务输入改成真实追问。"""
    result,calls=run(api,RuntimeError('synthetic'),mode='shadow')
    assert result['status']=='not_needed' and result['bindings']==[] and len(calls)==1
    assert result['shadow_result']['status']=='missing'


@pytest.mark.parametrize('case',['json','extra','candidate','type','source','span','low','nan','boolean','empty','status','overlap','goal'])
def test_invalid_model_output_clarifies_without_second_guess(api,case):
    """非法 JSON、候选外/跨类型/假来源/错 span/低可信/非法状态均澄清且最多调用一次。"""
    value=response()
    if case=='json':value='{bad json'
    elif case=='extra':value['confirmationAccepted']=True
    elif case=='candidate':value['bindings'][0]['candidate_key']='store:foreign'
    elif case=='type':value['bindings'][0]['resource_type']='voucher'
    elif case=='source':value['bindings'][0]['source_refs']=['invented-source']
    elif case=='span':value['bindings'][0]['mention_occurrence']=99
    elif case=='low':value['confidence']=0.5
    elif case=='nan':value['confidence']=float('nan')
    elif case=='boolean':value['confidence']=True
    elif case=='empty':value['bindings']=[]
    elif case=='status':value['status']='write_authorized'
    elif case=='overlap':value['bindings'].append(copy.deepcopy(value['bindings'][0]))
    else:value['bindings'][0]['goal_ref']='other-goal'
    result,calls=run(api,value)
    assert len(calls)==1 and result['status'] in {'missing','ambiguous','conflict'} and result['bindings']==[]


@pytest.mark.parametrize('value',[RuntimeError('synthetic'),'timeout'])
def test_model_error_and_timeout_clarify_once(api,value):
    """模型异常与超时保留稳定原因码，不输出异常正文或重试第二模型。"""
    result,calls=run(api,value,timeout=0.01)
    assert len(calls)==1 and result['status']=='missing' and result['model_calls']==1
    assert 'synthetic' not in str(result)


def test_known_selection_conflict_and_source_gap_cannot_be_overridden(api):
    """来源缺口或明确页面/语言冲突直接阻塞，模型不能以高分选择绕过确定证据。"""
    snap=snapshot([entity(identifier='store-a'),entity(identifier='store-b')],[presentation()])
    result,calls=run(api,response(),query='store-b',snapshot=snap,selection={'presentationId':'list-a','version':1,'ordinal':1})
    assert result['status']=='conflict' and calls==[]
    result,calls=run(api,response(),snapshot=snap.model_copy(update={'source_gap':True}))
    assert result['status']=='missing' and calls==[]


def test_unassociated_ordinal_cannot_be_model_guessed(api):
    """第二个缺少本轮唯一列表关联时，即使模型给出合法候选也不能自动绑定。"""
    value=response(bindings=[dict(candidate_key='store:store-b',resource_type='store',mention='第二个',mention_occurrence=1,
        source_refs=['source-1:2'],excluded=False,goal_ref=None)])
    result,calls=run(api,value,query='第二个',snapshot=snapshot([entity(identifier='store-a'),entity(identifier='store-b')],[presentation(associated=None)]))
    assert result['status'] in {'missing','ambiguous'} and result['bindings']==[] and len(calls)<=1


def test_budget_overflow_never_invokes_model(api):
    """完整请求超预算必须在发送前阻止，不先发请求再用服务端错误兜底。"""
    import conversation.budget as budgets
    result,calls=run(api,response(),budget=ModelBudget(profile(budgets,window_tokens=600)))
    assert calls==[] and result['reasonCode']=='context_too_large' and result['model_calls']==0


def test_deterministic_and_nonbusiness_paths_skip_model(api):
    """已有明确 ID 与确定非业务用途不增加模型调用，规则原句与对象均保持不变。"""
    result,calls=run(api,response(),query='store-a 的地址')
    assert result['status']=='resolved' and result['bindings'][0]['resource_id']=='store-a' and calls==[]
    result,calls=run(api,response(),query='你这个助手是谁',relevant=False)
    assert result['status']=='not_needed' and calls==[]


def test_active_exclusion_and_current_negation_cannot_be_overridden(api):
    """合法候选身份不代表可选，已生效排除项及本轮明确否定都不能转成正向绑定。"""
    snap=snapshot([entity(identifier='store-a'),entity(identifier='store-b')],constraints=({'status':'active','field':'excluded_entity','value':'store-b'},))
    result,calls=run(api,response(),snapshot=snap)
    assert result['status']=='missing' and result['bindings']==[] and len(calls)==1
    value=response(bindings=[dict(candidate_key='store:store-b',resource_type='store',mention='B店',mention_occurrence=1,
        source_refs=['source-1:2'],excluded=False,goal_ref=None)])
    result,calls=run(api,value,query='不是B店')
    assert result['status']=='missing' and result['bindings']==[]
