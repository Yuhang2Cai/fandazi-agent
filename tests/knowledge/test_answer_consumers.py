"""AG08消费者反例：真实状态机/摘要/目标事实必须保留全部审核片段，空结果不能标成功。

HTTP边界在离线测试中使用既有显式夹具；此模块不替代真实模型、Spring目录或交付许可验收。
"""

import asyncio
from types import SimpleNamespace

import pytest
from service.dag_runtime import _publish_read_results
from service.goal_runtime import _facts
from tests.test_agent_service_reads import build_read_app
from tests.test_agent_service_api import events, send


def rows():
    """七条不同合成规则用于捕获五条截断与只读首条；预期独立写在测试断言中。"""
    return [{"id": "source-" + str(index), "question": "合成问题" + str(index),
             "answer": "合成条件" + str(index) + "：不承诺真实到账。"} for index in range(7)]


def test_empty_faq_requires_clarification_instead_of_success():
    """空FAQ必须保存waiting_input并公开追问，不能发出run_completed。"""
    client, secret, repository, *_ = build_read_app("faq", {}, "query_faq", {"faqs": []})
    with client:
        output = events(send(client, secret, "尚未收录的规则是什么"))
    assert output[-1]["eventType"] == "input_required"
    assert output[-1]["status"] == "waiting_input"
    assert repository.load("fixture-run")["status"] == "waiting_input"


def test_dag_keeps_every_required_knowledge_fragment():
    """组合结果必须含第六、第七条，不能复用评价预览的五条截断规则。"""
    plan = SimpleNamespace(tasks=[SimpleNamespace(task_id="faq", depends_on=[])])
    async def emit(*args):
        """本场景只有知识正文，任何卡片事件都是非预期副作用。"""
        pytest.fail("纯知识结果不应生成业务卡片")
    result = asyncio.run(_publish_read_results(None, {"completedTasks": {"faq": {"faqs": rows()}}}, plan, emit))
    assert len(result) == 7
    assert "合成条件6：不承诺真实到账。" in result


@pytest.mark.parametrize("faqs", [[{"id": "bad", "question": "规则", "answer": ""}],
                                  [{"id": "same", "question": "规则", "answer": "内容"}] * 2])
def test_incomplete_or_duplicate_sources_cannot_be_grounded(faqs):
    """仅非空数组不能证明来源完整；空正文或重复来源应形成未完成事实。"""
    facts = _facts(SimpleNamespace(constraints={}), "query_faq", {}, {"faqs": faqs})
    assert facts["grounded"] is False
    assert not facts.get("answer")


def test_goal_answer_contains_all_sources_not_only_first():
    """目标恢复使用完整审核片段，不能只凭首条就丢掉其它限制。"""
    facts = _facts(SimpleNamespace(constraints={}), "query_faq", {}, {"faqs": rows()})
    assert facts["grounded"] is True
    assert "合成条件0：不承诺真实到账。" in facts["answer"]
    assert "合成条件6：不承诺真实到账。" in facts["answer"]


def test_composite_empty_knowledge_does_not_report_complete():
    """两个只读目标中优惠券成功不能掩盖知识空结果，完整DAG应停在澄清而非成功。"""
    from dag.models import DAGTask
    from service.engine import RunEngine
    from service.models import RunRequest
    from tests.test_agent_service_dag import CompositeClassifier, Planner
    from tests.test_agent_service_api import Extractor, MemoryStore, Tools

    class ReadTools(Tools):
        """边界替身只返回两种空集合；不用于真实召回正确率结论。"""
        async def invoke(self, name, payload, request, task_id, action_version=1):
            """返回合法协议结果，迫使状态机区分空业务列表与缺乏知识证据。"""
            return {"faqs": []} if name == "query_faq" else {"coupons": []}

    plan = Planner((DAGTask("faq", "faq", "query_faq", {"question": "尚未收录的规则"}),
                    DAGTask("coupons", "coupon", "query_coupon", {})))
    store = MemoryStore()
    engine = RunEngine(CompositeClassifier(), Extractor(), ReadTools(), store, plan)
    captured = []

    async def run():
        """使用生产RunEngine的组合入口收集最终事件，防止只测摘要辅助函数遗漏终态。"""
        async def emit(kind, payload, status="running", **kwargs):
            """保留状态与事件，供外层独立预期断言。"""
            captured.append((kind, status))
        await engine.execute(RunRequest(schemaVersion="2.0", userId="42", sessionId="knowledge-empty",
                             runId="knowledge-empty", traceId="knowledge-empty", query="解释规则并查优惠券", context={}), emit)

    asyncio.run(run())
    assert captured[-1] == ("input_required", "waiting_input")
    assert store.load("knowledge-empty")["status"] == "waiting_input"


@pytest.mark.parametrize('confirmed', [True, False])
def test_dag_resume_revalidates_knowledge_without_repeating_preparation(confirmed):
    """确认前已查知识在等待期间撤回：恢复必须走原工具权威校验，准备/写入各至多一次。"""
    from dag.models import DAGTask
    from service.engine import RunEngine
    from service.models import RunRequest, ToolFailure
    from tests.test_agent_service_dag import CompositeClassifier, Planner
    from tests.test_agent_service_api import Extractor, MemoryStore, Tools

    class RevokedTools(Tools):
        """第二次FAQ调用模拟权威拒绝；只用于恢复行为，不代替真实撤回数据库测试。"""
        faq_calls = 0
        async def invoke(self, name, payload, request, task_id, action_version=1):
            """记录FAQ重验次数，写业务仍沿原既有确认夹具。"""
            if name == "query_faq":
                self.faq_calls += 1
                if self.faq_calls > 1:
                    raise ToolFailure("DEPENDENCY_UNAVAILABLE", "原知识已撤回")
                return {"faqs": rows()[:1]}
            return await super().invoke(name, payload, request, task_id, action_version)

    tasks = (DAGTask("faq", "faq", "query_faq", {"question": "退款规则"}),
             DAGTask("prepare", "refund_after_sale", "prepare_refund", {"voucherId": "fixture-voucher-1"}),
             DAGTask("refund", "refund_after_sale", "request_refund",
                     {"voucherId": "${prepare.voucherId}", "reason": "行程调整", "confirmationGrantId": "${prepare.confirmationGrantId}"},
                     ("prepare",), True))
    tools, store = RevokedTools(), MemoryStore()
    engine = RunEngine(CompositeClassifier(), Extractor(), tools, store, Planner(tasks))

    async def turn(confirmed):
        """复用同一run恢复，明确确认只允许真实退款动作；知识没有旧许可豁免。"""
        captured = []
        async def emit(kind, payload, status="running", **kwargs):
            """保留可见正文，以便断言旧知识从未通过恢复摘要重新发出。"""
            captured.append((kind, payload, status))
        await engine.execute(RunRequest(schemaVersion="2.0", userId="42", sessionId="knowledge-resume", runId="knowledge-resume",
            traceId="resume-"+str(confirmed), query="确认退款" if confirmed else "说明退款规则并申请退款",
            context={"confirmationAccepted": confirmed}), emit)
        return captured

    first = asyncio.run(turn(False))
    assert first[-1][0] == "confirmation_required"
    # 未获确认的重新展示也必须重验知识，不能从早返回分支跳过原图及目标结果。
    second = asyncio.run(turn(confirmed))
    assert tools.faq_calls == 2, "旧知识检查点必须重新走权威校验"
    assert second[-1][2] != "succeeded"
    assert rows()[0]["answer"] not in str(second)
    assert [call[0] for call in tools.calls].count("prepare_refund") == 1
    assert [call[0] for call in tools.calls].count("request_refund") <= 1
    if not confirmed:
        assert [call[0] for call in tools.calls].count("request_refund") == 0
