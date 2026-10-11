"""CC-10真实远期回指回归：最早单独详情来自成对调用/核验结果，不能靠当前焦点或用户提及猜。"""
import pytest
from conversation.models import ConversationEvent
from conversation.resolver import resolve
from tests.test_coreference_rules import entity,snapshot,presentation


def history(*,detail=True,validated=True,exclude=False,gap=False):
    """人工固定两次详情的顺序，近期焦点指向B；原文和结果引用按真实账本协议构造。"""
    events=[];objects=[]
    for turn,identifier in ((1,'store-a'),(2,'store-b')):
        source=f'source-{turn}';name='get_store_detail' if detail else 'search_stores'
        row=entity(identifier=identifier);row['source_refs']=[source+':2'];objects.append(row)
        events.extend([
            ConversationEvent(source_id=source,turn_seq=turn,event_seq=0,run_id=f'run-{turn}',trace_id='trace',kind='user',body={'text':'查询门店'+identifier+'的地址'}),
            ConversationEvent(source_id=source,turn_seq=turn,event_seq=1,run_id=f'run-{turn}',trace_id='trace',kind='tool_call',body={'tool_name':name,'arguments':{'storeId':identifier}}),
            ConversationEvent(source_id=source,turn_seq=turn,event_seq=2,run_id=f'run-{turn}',trace_id='trace',kind='tool_result',body={
                'tool_name':name,'validated':validated,'tool_call_refs':[source+':1'],'source_refs':[source+':2'],'objects':[row]}),
            ConversationEvent(source_id=source,turn_seq=turn,event_seq=3,run_id=f'run-{turn}',trace_id='trace',kind='turn_closed',body={'status':'succeeded'})])
    constraints=({'field':'excluded_entity','value':'store-a','status':'active','goal_ref':None},) if exclude else ()
    return snapshot(objects,events=tuple(events),focus=({'entity_key':'store:store-b','resource_type':'store',
        'resource_id':'store-b','source_refs':['source-2:2']},),constraints=constraints,source_gap=gap)


def test_earliest_single_detail_uses_original_verified_result():
    """真实前缀先查A再查B，最早回指须稳定返回A及其工具结果来源，不能使用用户原文:0。"""
    result=resolve('最早单独查询的那家门店地址再给我',history(),source_id='current-source')
    assert result['status']=='resolved','完整最早详情证据不应交候选模型猜测'
    assert result['bindings'][0]['resource_id']=='store-a'
    assert result['bindings'][0]['source_refs']==['source-1:2']


@pytest.mark.parametrize('changes',[{'detail':False},{'validated':False},{'gap':True}])
def test_search_unverified_or_gapped_history_does_not_establish_earliest_detail(changes):
    """搜索列表、未核验输出或历史缺口都不能冒充最早单独打开的详情，仍须澄清。"""
    result=resolve('最早单独查询的那家门店地址再给我',history(**changes),source_id='current-source')
    assert result['status'] in {'ambiguous','missing'} and result['bindings']==[]


def test_excluding_earliest_object_does_not_silently_choose_next_one():
    """原最早对象已被排除时不得把第二家改称最早；保留冲突/缺失并等待用户明确。"""
    result=resolve('最早单独查询的那家门店地址再给我',history(exclude=True),source_id='current-source')
    assert result['status'] in {'missing','conflict'} and result['bindings']==[]


def test_earliest_detail_conflicts_with_another_verified_selection():
    """历史语义明确A而客户端合法选择B，两份证据冲突须澄清，不能默认页面或历史任一优先。"""
    snap=history().model_copy(update={'presentations':(presentation(ids=('store-a','store-b')), )})
    result=resolve('最早单独查询的那家门店地址再给我',snap,
        {'presentationId':'list-a','version':1,'ordinal':2},source_id='current-source')
    assert result['status']=='conflict' and result['bindings']==[]
