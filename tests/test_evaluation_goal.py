"""评测目标回归：真实流程终结不能掩盖错误意图、缺失工具或卡片。"""
import asyncio
import httpx
from evaluation.gateway import measure_gateway
from evaluation.models import ScenarioCase


def test_completed_wrong_intent_is_not_goal_success():
    """构造真实网关结构的错分响应，防止COMPLETED被统计为用户目标成功。"""
    case = ScenarioCase(case_id="wrong", query="查询退款规则", expected={"intent": "faq", "tools": ["query_faq"], "task_success": True})
    def response(request):
        """只替代外部HTTP边界，评分仍执行正式解析及目标核对。"""
        return httpx.Response(200, json={"status": "COMPLETED", "events": [
            {"type": "intent_decided", "payload": {"intent": "refund_after_sale", "isComposite": False}},
            {"type": "tool_result", "payload": {"toolName": "list_user_vouchers"}}], "cards": []})
    async def run():
        """异步客户端生命周期由测试关闭，不创建数据库或模型请求。"""
        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
            return await measure_gateway(case, client, "http://test", "synthetic", "synthetic")
    result = asyncio.run(run())
    assert result.observed["task_success"] is False
    assert result.observed["workflow_completed"] is True


def test_public_flat_cards_and_confirmation_summary_are_observed():
    """公开网关返回type而非内部cardType，待确认摘要也应作为真实确认卡观测。"""
    case = ScenarioCase(case_id="cards", query="推荐门店", expected={"cards": ["store"], "task_success": True})
    async def run():
        """沿正式公开协议解析器运行，不把内部NDJSON字段混入网关样例。"""
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200,
            json={"status": "COMPLETED", "events": [], "cards": [{"type": "store", "resourceId": "synthetic"}]}))) as client:
            return await measure_gateway(case, client, "http://test", "synthetic", "synthetic")
    result = asyncio.run(run())
    assert result.observed["cards"] == ["store"]
    assert result.observed["task_success"] is True
