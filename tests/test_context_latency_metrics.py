"""CC-10性能口径：进度心跳不算有效内容，十三类协议不依赖已删除的isComposite字段。"""
import asyncio,json
import httpx
from evaluation.models import ScenarioCase,EvaluationResult
from evaluation.gateway import measure_gateway
from evaluation.scorers import summarize


def test_current_gateway_label_and_top_level_tool_are_observed():
    """真实2.x公开协议只有唯一标签，工具名在顶层；旧解析不能因缺isComposite报错漏算。"""
    case=ScenarioCase(case_id='intent13',query='说明平台帮助',expected={'intent':'faq','tools':['query_faq']})
    async def perform():
        """网络边界用固定公开结构，其余解析、目标判定均运行实际代码。"""
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={
            'status':'COMPLETED','events':[{'type':'intent_decided','payload':{'intent':'faq'}},
                {'type':'tool_result','toolName':'query_faq','payload':{'result':{'ok':True}}}], 'cards':[]}))) as client:
            return await measure_gateway(case,client,'http://synthetic','synthetic','synthetic')
    result=asyncio.run(perform())
    assert result.error_type is None and result.observed['task_success'] is True


def test_progress_and_empty_messages_are_not_effective_content():
    """只有用户可用文字、卡片或追问/确认才是首条有效内容，不能用run_started/progress粉饰延迟。"""
    from evaluation import gateway
    assert hasattr(gateway,'is_effective_content'),'缺少有效内容口径'
    for event in ({'type':'run_started','payload':{}},{'type':'progress','payload':{'label':'处理中'}},
        {'type':'text_delta','payload':{'delta':'  '}},{'type':'run_completed','payload':{}},
        {'type':'tool_result','payload':{'result':{'ok':True}}}):
        assert not gateway.is_effective_content(event)
    for event in ({'type':'text_delta','payload':{'delta':'已取消'}},{'type':'run_completed','payload':{'message':'已取消'}},
        {'type':'card','payload':{'card':{'cardType':'store'}}},
        {'type':'input_required','payload':{'question':'请选对象'}},
        {'type':'confirmation_required','payload':{'summary':{'action':'create_group_buy_order'}}}):
        assert gateway.is_effective_content(event)


def test_latency_summary_preserves_unmeasured_content():
    """首事件与有效内容独立汇总，未观察有效内容时保持空分母，不以完整响应耗时补造。"""
    assert 'first_content_ms' in EvaluationResult.model_fields,'结果契约缺首条有效内容'
    results=[EvaluationResult(case_id='a',observed={},elapsed_ms=100,first_event_ms=2,first_content_ms=60),
        EvaluationResult(case_id='b',observed={},elapsed_ms=110,first_event_ms=3)]
    stats=summarize(results,[{},{}])
    assert stats['first_content_ms']=={'p50':60,'p95':60,'measured':1,'unmeasured':1}


def test_complete_latency_stops_at_http_response_before_observer_cleanup():
    """SSE未及时交付时清理等待不属于HTTP完整响应耗时，避免额外500毫秒污染三档对照。"""
    case=ScenarioCase(case_id='cancel',query='取消',expected={})
    async def perform():
        """固定毫秒级HTTP响应而无有效SSE内容，让真实观察器走有限清理等待。"""
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={
            'status':'CANCELLED','events':[],'cards':[]}))) as client:
            started=asyncio.get_running_loop().time()
            result=await measure_gateway(case,client,'http://synthetic','synthetic','synthetic')
            wall_ms=(asyncio.get_running_loop().time()-started)*1000
            return result,wall_ms
    result,wall=asyncio.run(perform())
    assert wall-result.elapsed_ms>=350,'完整HTTP耗时混入了SSE清理等待'
    assert result.first_content_ms is None,'未观察有效内容不能由HTTP耗时补造'
