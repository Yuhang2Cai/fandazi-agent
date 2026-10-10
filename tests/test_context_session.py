"""CC-09 固定上下文调用会话测试：精确真实包装、同版本与按运行过滤必要事实。"""
import importlib
from pathlib import Path
import pytest
from conversation.budget import ModelBudget
import conversation.budget as budgets
from tests.test_context_budget import profile
from tests.test_coreference_rules import snapshot,entity


@pytest.fixture
def api():
    """指定缺少固定会话模块的断言建立红测。"""
    assert Path(__file__).resolve().parents[1].joinpath('conversation/session.py').is_file(),'CC-09 尚未实现固定上下文会话'
    return importlib.import_module('conversation.session')


def settings(**changes):
    """快模型使用不同窗口/输出预留，仍沿用同一快照；都是明确合成配置。"""
    profiles={name:profile(budgets,**changes).model_dump() for name in ('fast_classify','heavy_classify','slot_extract','plan','reply')}
    return {'budget':{'profiles':profiles}}


def test_systemone_counts_actual_state_and_questions_without_fake_max_tokens(api):
    """SDK真实包装只有 model/state/questions，完整核算问题定义，不伪造原生聊天请求。"""
    original=snapshot([entity()]);session=api.ContextSession(original,'run-current',settings(),current_source_id='current-source')
    request={'model':'synthetic-test','state':'既有十三类背景','questions':{'intent':{'type':'choice','criteria':{'store_info':'查门店'}}}}
    rendered=session.render('fast_classify','这家几点开门',request)
    assert set(rendered)=={'model','state','questions'} and rendered['questions']==request['questions']
    assert '这家几点开门' in rendered['state'] and 'store-a' in rendered['state'] and request['state']=='既有十三类背景'
    measured=session.observations[-1]['measurement']
    assert measured['input_tokens']==budgets.count_text(budgets.serialize_request(rendered))+20 and measured['fits']


def test_same_snapshot_different_profiles_and_no_foreign_run_constraints(api):
    """不同模型分别渲染但共享版本；上一运行的限制与停点不得当成本次有效事实。"""
    from conversation.models import ConversationEvent
    event=ConversationEvent(source_id='old-source',turn_seq=1,event_seq=0,run_id='old-run',trace_id='old-trace',kind='user',body={'text':'旧限制'})
    prior={'fact_id':'old-fact','status':'active','field':'quantity','value':99,'scope':'current_run','source_refs':['old-source:0']}
    snap=snapshot([entity()],events=(event,),constraints=(prior,),pending=({'run_id':'old-run','phase':'waiting_input','objects':{}},))
    config=settings();config['budget']['profiles']['heavy_classify']['output_tokens']=300
    session=api.ContextSession(snap,'new-run',config)
    first=session.render('fast_classify','这家呢',{'model':'synthetic-test','state':'背景','questions':{'intent':{}}})
    second=session.render('heavy_classify','这家呢',{'model':'synthetic-test','messages':[{'role':'user','content':'固定分类提示'}]})
    assert 'old-fact' not in first['state'] and 'old-run' not in first['state'] and '99' not in first['state']
    assert [row['snapshot_version'] for row in session.observations]==[5,5] and second['max_tokens']==300
    assert session.observations[0]['measurement']['output_tokens']==200


def test_overflow_or_model_mismatch_stops_before_send(api):
    """最小材料过大或调用模型与已核实预算不符时不返回可发送请求。"""
    session=api.ContextSession(snapshot([entity()]),'run',settings(window_tokens=600))
    with pytest.raises(api.ContextUnavailable):session.render('slot_extract','完整原句',{'model':'synthetic-test','messages':[{'role':'user','content':'模板'*1000}]})
    session=api.ContextSession(snapshot([entity()]),'run',settings())
    with pytest.raises(api.ContextUnavailable):session.render('slot_extract','原句',{'model':'another-model','messages':[]})


def test_nonbusiness_view_drops_financial_objects_but_preserves_topic(api):
    """闲聊和帮助只取话题材料，不能把旧订单/退款原因重新加入回答提示。"""
    snap=snapshot([entity('order','order-private')],constraints=({'fact_id':'topic','status':'active','field':'topic','value':'猫的故事',
        'scope':'current_run','run_id':'run','source_refs':['source-1:0']},))
    session=api.ContextSession(snap,'run',settings())
    rendered=session.render('reply','接着讲',{'model':'synthetic-test','messages':[]},intent='chitchat',purpose='chat')
    assert 'order-private' not in str(rendered) and '猫的故事' in str(rendered)


def test_chat_continuation_uses_only_tagged_dialogue_and_no_business_resolution(api):
    """继续讲故事需有实际话题上下文；财务工具、退款原因和业务绑定不能混入闲聊。"""
    from conversation.models import ConversationEvent
    rows=tuple(ConversationEvent(source_id=source,turn_seq=turn,event_seq=seq,run_id='run-'+source,trace_id='trace',kind=kind,body=body)
        for source,turn,seq,kind,body in [('chat-source',1,0,'user',{'text':'讲一只猫的故事'}),
            ('chat-source',1,1,'assistant',{'intent':'chitchat','event_type':'run_completed','message':'小猫叫团团，正在找妈妈。'}),
            ('chat-source',1,2,'turn_closed',{'status':'succeeded'}),
            ('business-source',2,0,'user',{'text':'退款原因：私密行程'}),
            ('business-source',2,1,'assistant',{'intent':'refund_after_sale','message':'未提交'}),
            ('business-source',2,2,'turn_closed',{'status':'waiting_input'})])
    binding={'entity_key':'order:order-private','resource_id':'order-private','resource_type':'order','source_refs':['business-source:1']}
    session=api.ContextSession(snapshot([entity('order','order-private')],events=rows),'new-run',settings(),resolution={'status':'resolved','bindings':[binding]})
    rendered=session.render('reply','接着讲',{'model':'synthetic-test','messages':[]},intent='chitchat',purpose='chat')
    assert '团团' in str(rendered) and '讲一只猫' in str(rendered)
    assert '私密行程' not in str(rendered) and 'order-private' not in str(rendered)
