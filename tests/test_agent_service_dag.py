"""新服务 DAG 回归：恢复使用可信检查点，确认前禁止写入，不能混入历史外卖工具。"""

import asyncio
import copy
from dataclasses import replace

from dag.models import DAGPlan, DAGTask
from intent.models import ModelDecision
from service.engine import RunEngine
from service.models import RunRequest
from tests.test_agent_service_api import Classifier, Extractor, MemoryStore, Tools


class CompositeClassifier(Classifier):
    """固定复合标签，只检验编排与执行，不冒充在线分类准确率测量。"""

    def decide(self, query, trace_id):
        """一次分类得到复杂度与主意图；恢复时不得重复分类。"""
        return replace(super().decide(query, trace_id), is_composite=True)


class Planner:
    """返回固定安全计划，用实际规划入口捕获当前工具白名单。"""

    def __init__(self, tasks):
        """注入准备节点和等待用户的写节点。"""
        self.tasks, self.calls = tasks, []

    async def plan(self, request, retry_feedback=()):
        """记录模型所见工具，禁止依赖旧外卖注册表。"""
        self.calls.append(request)
        return DAGPlan("fixture-plan", "test-boundary", "1", self.tasks)


def test_dag_confirmation_resume_does_not_repeat_successful_prepare():
    """检查点恢复应复用已准备凭证，但只有本次明确确认的节点可执行。"""
    tasks = (DAGTask("prepare", "refund_after_sale", "prepare_refund", {"voucherId": "fixture-voucher-1"}),
             DAGTask("refund", "refund_after_sale", "request_refund",
                     {"voucherId": "${prepare.voucherId}", "reason": "行程调整", "confirmationGrantId": "${prepare.confirmationGrantId}"},
                     ("prepare",), True))
    planner, tools, store = Planner(tasks), Tools(), MemoryStore()
    engine = RunEngine(CompositeClassifier(), Extractor(), tools, store, planner)

    async def roundtrip(query, confirmed=False):
        """模拟可信 Spring 请求，收集真正的运行事件而不是直接检查计划对象。"""
        request = RunRequest(schemaVersion="1.1", userId="42", sessionId="fixture-session", runId="dag-run",
                             traceId=query, query=query, context={"confirmationAccepted": confirmed})
        captured = []

        async def emit(kind, payload, status="running", **kwargs):
            """保留事件内容，验证没有凭证泄漏。"""
            captured.append(dict(eventType=kind, payload=copy.deepcopy(payload), status=status))

        await engine.execute(request, emit)
        return captured

    first = asyncio.run(roundtrip("查券并申请退款"))
    assert first[-1]["eventType"] == "confirmation_required"
    assert "isolated-reference" not in str(first)
    second = asyncio.run(roundtrip("确认退款", True))
    assert second[-1]["status"] == "succeeded"
    assert [item[0] for item in tools.calls] == ["prepare_refund", "request_refund"]
    assert len(planner.calls) == 1
    assert len(planner.calls[0].allowed_tools) == 17
    assert "top_menu" not in {item.name for item in planner.calls[0].allowed_tools}
    # 输出 Schema 必须自包含且只描述本工具，防止每个节点重复整份文档放大提示词与延迟。
    import json
    assert len(json.dumps([item.output_schema for item in planner.calls[0].allowed_tools])) < 80000
    assert all("tools" not in item.output_schema for item in planner.calls[0].allowed_tools)


def test_dag_rejects_model_literal_confirmation_grant():
    """模型不能自行编造授权值，即使字符串满足工具 Schema 也必须整体拒绝。"""
    planner = Planner((DAGTask("refund", "refund_after_sale", "request_refund",
                              {"voucherId": "fixture-voucher-1", "reason": "调整", "confirmationGrantId": "invented"}, (), True),))
    tools, store = Tools(), MemoryStore()
    engine = RunEngine(CompositeClassifier(), Extractor(), tools, store, planner)
    request = RunRequest(schemaVersion="1.1", userId="42", sessionId="fixture-session", traceId="reject",
                         runId="invalid-plan", query="退款并查券", context={})
    captured = []

    async def emit(kind, payload, status="running", **kwargs):
        """保存整体拒绝结果，确保没有先执行一部分写操作。"""
        captured.append((kind, payload))

    asyncio.run(engine.execute(request, emit))
    assert captured[-1][0] == "error"
    assert not tools.calls
