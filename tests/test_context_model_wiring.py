"""CC-08接线验收：已验收模型结果进入固定会话且不会被后续规则重算覆盖；默认仍关闭。"""
import inspect,json
import pytest,yaml
from tests.test_context_execution import engine_case,run
from tests.test_context_interpretation import output
from tests.test_conversation_store import repository
from tests.test_coreference_rules import entity
from conversation.models import ConversationEvent


def test_model_binding_requires_release_and_matching_budget(tmp_path,monkeypatch):
    """合法证据可以在合成部署开启，模型预算漂移则启动拒绝，防止永远拒绝的假门槛。"""
    from conversation.settings import load_settings
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    settings=yaml.safe_load((root/'config/conversation_context.yaml').read_text(encoding='utf-8'))
    quality=yaml.safe_load((root/'config/context_coreference_evaluation.yaml').read_text(encoding='utf-8'))
    settings['features'].update(collect_events=True,inject_context=True,deterministic_binding=True,model_binding=True)
    settings['budget']['profiles']={name:dict(quality['profile']) for name in
        ('fast_classify','heavy_classify','slot_extract','plan','reply','summary','coreference')}
    settings['quality']['release_ref']='docs/verification/context-coreference/cc08-release-r6.json'
    source=tmp_path/'settings.yaml';source.write_text(yaml.safe_dump(settings),encoding='utf-8')
    monkeypatch.setenv('CONVERSATION_SYNTHETIC_ONLY','1')
    assert load_settings(source)['features']['model_binding'],'通过冻结证据后应能显式开启合成装配'
    settings['budget']['profiles']['coreference']['output_tokens']=1000;source.write_text(yaml.safe_dump(settings),encoding='utf-8')
    with pytest.raises(ValueError):load_settings(source)


def test_model_binding_is_used_once_without_later_rule_overwrite(repository):
    """两个历史门店无焦点时模型选择合法已知对象，真实引擎须用同一解析结果读详情。"""
    from service.engine import RunEngine
    from tests.test_context_execution import ReadTools
    from tests.test_agent_service_reads import STORE_ID
    assert 'context_model_resolver' in inspect.signature(RunEngine).parameters,'实际状态机没有模型指代入口'
    case=engine_case(repository,'store_info',output(purpose_evidence='地址'));engine,scope,ledger,*_=case
    engine.tools=ReadTools()
    initial=[ConversationEvent(source_id='source-1',turn_seq=1,event_seq=0,run_id='old-run',trace_id='trace-1',kind='user',body={'text':'前面的公开门店'}),
        ConversationEvent(source_id='source-1',turn_seq=1,event_seq=1,run_id='old-run',trace_id='trace-1',kind='tool_result',
            body={'validated':True,'tool_name':'search_stores','objects':[
                {**entity(identifier=identifier),'source_refs':['source-1:1']} for identifier in ('store-a',STORE_ID)]})]
    ledger.append_events(scope,tuple(initial),0);calls=[]
    async def bind(query,session,selection):
        """只替代模型网络，测试原状态机如何消费合法结果，不冒充真实模型质量测量。"""
        calls.append(query)
        return dict(status='resolved',bindings=[dict(mention='B店',start=0,end=2,entity_key='store:'+STORE_ID,resource_type='store',
            resource_id=STORE_ID,source_refs=['source-1:1'],excluded=False,goal_ref=None)],mentions=[],candidates=[],
            contextVersion=session.snapshot.version,resolverVersion='deterministic-context-r5',model_calls=1)
    engine.context_model_resolver=bind
    # 这里只核对模型结果抵达现有解释器；避免混入合成工具响应格式与目标UUID的无关失败。
    seen=[];original=engine.extractor.interpret
    async def interpret(query,context,intent,session):
        """记录真实固定会话后继续原解释校验，不直接返回工具成功。"""
        seen.append(session.resolution);return await original(query,context,intent,session)
    engine.extractor.interpret=interpret
    run(case,'B店地址呢',turn=2)
    assert calls==['B店地址呢'] and seen[0]['bindings'][0]['resource_id']==STORE_ID
    assert case[3].load('run-current')['slots'].get('storeId')==STORE_ID,'模型解析不能被后续not_needed规则抹掉'


def test_new_explicit_public_id_does_not_need_historical_candidate_model(repository):
    """查询新的明确UUID应直接交真实工具查证，不能因历史候选不含新ID被模型降为追问。"""
    from tests.test_context_execution import ReadTools
    from tests.test_agent_service_reads import STORE_ID
    case=engine_case(repository,'store_info',output(slots={'storeId':STORE_ID}));engine,scope,ledger,*_=case
    engine.tools=ReadTools();calls=[]
    # 历史确实只有旧门店；不能预先把本轮新门店塞入候选集来掩盖问题。
    ledger.append_events(scope,(
        ConversationEvent(source_id='source-1',turn_seq=1,event_seq=0,run_id='old',trace_id='old',kind='user',body={'text':'旧门店'}),
        ConversationEvent(source_id='source-1',turn_seq=1,event_seq=1,run_id='old',trace_id='old',kind='tool_result',
            body={'validated':True,'tool_name':'get_store_detail','objects':[entity(identifier='store-a')]})),0)
    async def bind(query,session,selection):
        """模拟模型拒绝候选外的新ID；这一网络边界在明确无指代表达时根本不应调用。"""
        calls.append(query)
        return dict(status='missing',bindings=[],mentions=[],candidates=[],clarification='请明确引用的对象。',
            contextVersion=session.snapshot.version,model_calls=1)
    engine.context_model_resolver=bind
    events=run(case,'查询门店'+STORE_ID+'的地址',turn=2)
    assert calls==[],'明确本轮ID无需从历史候选中再猜一次'
    assert events[-1]['kind']=='run_completed'
    assert any(row[0]=='get_store_detail' and row[1].get('storeId')==STORE_ID for row in engine.tools.calls)


def test_explicit_id_gate_keeps_reference_and_page_conflict_checks():
    """UUID只允许跳过多余模型调用，不取消代词消歧，也不把页面冲突当成可信选择。"""
    from service.engine import RunEngine
    from tests.test_agent_service_reads import STORE_ID
    assert hasattr(RunEngine,'_explicit_id_without_reference'),'尚未添加明确ID网络调用门控'
    query='查询门店'+STORE_ID+'的地址'
    assert RunEngine._explicit_id_without_reference(query,{'status':'not_needed'})
    assert not RunEngine._explicit_id_without_reference(query+'和那家',{'status':'missing'})
    assert not RunEngine._explicit_id_without_reference(query,{'status':'conflict'})
    assert not RunEngine._explicit_id_without_reference('最早查过的门店地址',{'status':'not_needed'})
