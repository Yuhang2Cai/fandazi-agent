"""核对实际协议的planId及单卡事件，防止评测因错误事件名漏算真实能力。"""
import asyncio
import json
import httpx
from evaluation.models import ScenarioCase
from evaluation.runner import measure


def test_protocol_events_are_observed():
    """合成传输仅用于解析器回归；在线结果必须由runner真实请求另行生成。"""
    events = [dict(eventType="intent_decided", payload=dict(intent="faq", isComposite=True), status="running"),
              dict(eventType="tool_result", payload=dict(toolName="query_faq"), planId="real-plan", status="running"),
              dict(eventType="card", payload=dict(card=dict(cardType="store")), status="running"),
              dict(eventType="run_completed", payload={}, status="succeeded")]
    async def run():
        """只模拟HTTP字节层，复用正式measure的逐行消费和统计转换。"""
        def handle(request):
            return httpx.Response(200, content="\n".join(json.dumps(e) for e in events))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await measure(ScenarioCase(case_id="parser", query="测试", expected={}), client,
                                 "http://test", "synthetic", "x"*48)
    result = asyncio.run(run())
    assert result.observed["dag"] is True
    assert result.observed["cards"] == ["store"]
    assert result.observed["tools"] == ["query_faq"]
    assert result.observed["task_success"] is True
