"""知识节点目标归属的传输反例；仅测试组件边界，不代替真实双服务和目标恢复验收。"""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from service.models import RunRequest, ToolFailure
from tests.test_spring_tool_client import build_client, tool_case


def request():
    """构造两个已获准目标的合成轮次；完整目标集与单个工具的归属应保持不同职责。"""
    fence = dict(scope=dict(userId="isolated-user", sessionId="isolated-session", conversationEpoch="epoch-goal"),
                 conversationTaskId="conversation-goal", runId="isolated-run", turnId="turn-goal",
                 focusVersion=2, taskVersion=3, executionGeneration=1)
    return RunRequest(schemaVersion="2.3", userId="isolated-user", sessionId="isolated-session",
                      traceId="trace-goal", runId="isolated-run", query="说明规则并查订单",
                      context=dict(taskAdmission=dict(fence=fence), goalContext=dict(
                          goalRevision=2, planRevision=2, effectVersion=0, goalIds=["goal-faq", "goal-orders"])))


def test_tool_fence_contains_only_its_persisted_node_goals():
    """工具只关联自己的目标；Spring响应仍返回完整任务目标，不能把全局上下文缩成一个目标。"""
    req = request()
    req._tool_goal_ids = ("goal-faq",)
    payload, data = tool_case("query_faq")
    client, _, calls = build_client(lambda _: httpx.Response(200, headers={"X-Knowledge-Authority": "delivery-v1"},
        json=dict(schemaVersion="2.1", ok=True, data=data, error=None, goalContext=req.context["goalContext"])))
    assert asyncio.run(client.invoke("query_faq", payload, req, "faq", 1)) == data
    assert json.loads(calls[0].content)["goalFence"]["goalIds"] == ["goal-faq"]
    assert req.context["goalContext"]["goalIds"] == ["goal-faq", "goal-orders"]


def test_engine_derives_node_scope_from_active_goal_contracts():
    """生产准备流程从已激活合同取目标，独立只读请求副本不能修改共享请求。"""
    from service.engine import RunEngine
    from tests.test_agent_service_api import Extractor, MemoryStore, Tools
    from tests.test_agent_service_dag import CompositeClassifier

    class Runtime:
        """提供已激活的两个节点合同，模拟状态只用于检查准备阶段的身份选择。"""
        def active(self):
            """返回当前任务认领上下文；两个目标不能因同处一个任务而互相认领工具。"""
            return dict(goal_runtime=SimpleNamespace(contracts=(
                SimpleNamespace(goal_id="goal-faq", node_ids=("faq",), cancelled=False),
                SimpleNamespace(goal_id="goal-orders", node_ids=("orders",), cancelled=False))))

        async def action_version(self, *args):
            """固定合成动作版本，避免将动作分配机制引入本归属用例。"""
            return 1

    async def run():
        """只执行真实准备代码，不发HTTP或调用模型。"""
        engine = RunEngine(CompositeClassifier(), Extractor(), Tools(), MemoryStore())
        engine.task_runtime = Runtime()
        async def emit(*args, **kwargs):
            """忽略进度，断言直接检查准备好的网络信封身份。"""
        req = request()
        prepared = await engine._prepare_call({}, req, emit, "query_faq", {"question": "规则"}, "查规则", "faq")
        assert getattr(prepared.network_request, "_tool_goal_ids", None) == ("goal-faq",)
        assert getattr(req, "_tool_goal_ids", None) is None
    asyncio.run(run())


def test_unknown_node_goal_is_rejected_before_network():
    """内部归属损坏不能把未知目标送给后端，更不能退回整个任务目标。"""
    req = request()
    req._tool_goal_ids = ("foreign-goal",)
    client, _, calls = build_client(lambda _: pytest.fail("非法目标不应发送HTTP"))
    with pytest.raises(ToolFailure):
        asyncio.run(client.invoke("query_faq", {"question": "规则"}, req, "faq", 1))
    assert not calls


def test_changed_knowledge_goal_allocates_new_action_key():
    """同节点同问句转给新目标必须换动作键；未变目标重试仍复用，不能覆盖旧绑定。"""
    from unittest.mock import AsyncMock
    from conversation.task_control import TaskRuntime

    async def run():
        """使用真实动作分配逻辑，持久化替身仅避免本组件用例依赖数据库。"""
        runtime = TaskRuntime(None, None)
        runtime.settle_invalidation = AsyncMock()
        runtime.guard = AsyncMock()
        runtime.save = AsyncMock()
        contract = SimpleNamespace(goal_id="goal-faq", node_ids=("faq",), cancelled=False)
        ctx = dict(request=request(), fence=dict(executionGeneration=1), action_lock=asyncio.Lock(),
                   goal_runtime=SimpleNamespace(contracts=(contract,)))
        token = runtime.current.set(ctx)
        try:
            state = {}
            first = await runtime.action_version(state, "faq", "query_faq", {"question": "规则"})
            assert await runtime.action_version(state, "faq", "query_faq", {"question": "规则"}) == first
            contract.goal_id = "goal-orders"
            assert await runtime.action_version(state, "faq", "query_faq", {"question": "规则"}) > first
        finally:
            runtime.current.reset(token)
    asyncio.run(run())
