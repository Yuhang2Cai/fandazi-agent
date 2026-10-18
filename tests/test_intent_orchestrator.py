"""验证当前团购意图契约的离线回归，依赖真实模块与受控外部替身。

本次将现行测试输入迁移到团购标签；历史实验脚本和结果保持原版本，不能横向混比。
"""

from dataclasses import dataclass

import pytest

from intent.models import ModelDecision
from intent.orchestrator import IntentDecisionOrchestrator
from intent.policy import DecisionPolicy


@dataclass
class FakeClassifier:
    """记录调用次数并返回预设结果，模拟三层分类器。"""

    result: ModelDecision | None = None
    error: Exception | None = None
    calls: int = 0
    last_query: str | None = None
    failure_reason: str = "exact_rule_miss"

    def classify(self, query: str) -> ModelDecision | None:
        """记录一次调用后返回结果或抛出预设异常。"""
        self.calls += 1
        self.last_query = query
        if self.error:
            raise self.error
        return self.result

    @property
    def last_failure_reason(self) -> str:
        """暴露与真实本地分类器相同的失败原因接口。"""
        return self.failure_reason


class FakeAuditRepository:
    """记录审计请求，或模拟 MySQL 不可用。"""

    def __init__(self, error: Exception | None = None):
        self.error = error
        self.calls = 0
        self.decisions = []

    def record(self, decision, query, metadata):
        """记录一次审计调用，并保留传入的决策对象供断言使用。"""
        self.calls += 1
        if self.error:
            raise self.error
        self.decisions.append((decision, query, metadata))


@pytest.fixture
def orchestrator_fakes():
    """创建一组不依赖真实模型和数据库的编排器测试替身。"""
    local = FakeClassifier()
    decision_model = FakeClassifier()
    fallback_model = FakeClassifier()
    audit = FakeAuditRepository()
    orchestrator = IntentDecisionOrchestrator(
        local_classifier=local,
        decision_model=decision_model,
        fallback_model=fallback_model,
        policy=DecisionPolicy(0.80, 0.10),
        audit_repository=audit,
        template_version="group-buying-intent-v1",
    )
    return type(
        "OrchestratorFakes",
        (),
        {
            "orchestrator": orchestrator,
            "local": local,
            "decision_model": decision_model,
            "fallback_model": fallback_model,
            "audit": audit,
        },
    )()


def model_result(intent: str, confidence: float) -> ModelDecision:
    """构造最高候选与最终意图一致的模型结果。"""
    return ModelDecision(
        intent=intent,
        confidence=confidence,
        scores={intent: confidence, ("chitchat" if intent == "faq" else "faq"): max(0.0, confidence - 0.30)},
    )


def composite_model_result(intent: str, confidence: float) -> ModelDecision:
    """复合夹具只产生第十三类，传入旧 intent 不再用作另一个主意图。"""
    return ModelDecision("composite", confidence, {"composite":confidence,"faq":max(0.,confidence-.3)})


def test_local_hit_skips_both_models(orchestrator_fakes):
    """本地规则命中后不应调用第二层和第三层。"""
    orchestrator_fakes.local.result = model_result("greeting", 1.0)

    decision = orchestrator_fakes.orchestrator.decide("你好")

    assert decision.intent == "greeting"
    assert decision.source == "local_rule"
    assert orchestrator_fakes.decision_model.calls == 0
    assert orchestrator_fakes.fallback_model.calls == 0


def test_low_confidence_calls_heavy_fallback(orchestrator_fakes):
    """第二层低置信度时应进入第三层，并保留触发回退的原因。"""
    orchestrator_fakes.decision_model.result = model_result("group_buy_order", 0.51)
    orchestrator_fakes.fallback_model.result = model_result("refund_after_sale", 0.88)

    decision = orchestrator_fakes.orchestrator.decide("团购券无法使用怎么退款")

    assert decision.intent == "refund_after_sale"
    assert decision.source == "router_fallback"
    assert decision.fallback_reason == "low_confidence"
    assert orchestrator_fakes.fallback_model.calls == 1


def test_all_layers_fail_returns_out_of_scope(orchestrator_fakes):
    """第二层和第三层都失败时，必须稳定返回平台范围外意图。"""
    orchestrator_fakes.decision_model.error = TimeoutError("decision timeout")
    orchestrator_fakes.fallback_model.error = TimeoutError("fallback timeout")

    decision = orchestrator_fakes.orchestrator.decide("???")

    assert decision.intent == "out_of_scope"
    assert decision.source == "fallback"
    assert decision.fallback_reason == "router_fallback_error"


def test_audit_failure_does_not_break_decision(orchestrator_fakes):
    """审计库异常不能阻塞已经完成的意图判断。"""
    orchestrator_fakes.local.result = model_result("greeting", 1.0)
    orchestrator_fakes.audit.error = RuntimeError("mysql unavailable")

    decision = orchestrator_fakes.orchestrator.decide("你好")

    assert decision.intent == "greeting"
    assert "mysql unavailable" in decision.audit_error


def test_accepted_decision_model_skips_heavy_fallback(orchestrator_fakes):
    """第二层结果达到策略阈值时，不应继续调用第三层。"""
    orchestrator_fakes.decision_model.result = model_result("group_buy_order", 0.90)

    decision = orchestrator_fakes.orchestrator.decide("查看订单")

    assert decision.intent == "group_buy_order"
    assert decision.source == "decision_model"
    assert orchestrator_fakes.fallback_model.calls == 0


def test_accepted_decision_preserves_composite_state(orchestrator_fakes):
    """第二层成功时，复合标记和复杂度置信度必须进入统一决策结果。"""
    orchestrator_fakes.decision_model.result = composite_model_result(
        "store_recommendation", 0.90
    )

    decision = orchestrator_fakes.orchestrator.decide("推荐餐厅，再查一下评价")

    assert decision.intent == "composite"
    assert not hasattr(decision, "complexity_confidence")


def test_local_failure_reason_is_preserved_for_second_layer(orchestrator_fakes):
    """第一层失败原因应保留到第二层成功结果，方便按原因统计路由质量。"""
    orchestrator_fakes.local.failure_reason = "lossy_cleanup"
    orchestrator_fakes.decision_model.result = model_result("faq", 0.90)

    decision = orchestrator_fakes.orchestrator.decide("你好请问 https://example.com")

    assert decision.source == "decision_model"
    assert decision.fallback_reason == "lossy_cleanup"


def test_task_control_prefix_only_focuses_model_and_preserves_original_audit(orchestrator_fakes):
    """本地整句未命中后，任务控制前缀不应遮蔽退款目标；审计仍必须保存完整原句。"""
    original='保留已经完成的结果，这次只需要帮我查看团购退款处理到哪一步。'
    orchestrator_fakes.decision_model.result=model_result('refund_after_sale',.91)

    decision=orchestrator_fakes.orchestrator.decide(original)

    assert decision.intent=='refund_after_sale'
    assert orchestrator_fakes.local.last_query==original
    assert orchestrator_fakes.decision_model.last_query=='帮我查看团购退款处理到哪一步。'
    assert orchestrator_fakes.audit.decisions[0][1]==original


def test_task_control_focus_is_shared_by_fast_and_heavy_models(orchestrator_fakes):
    """快模型低置信度进入重型时，两层必须分类同一业务焦点，不能在兜底重新混入控制前缀。"""
    original='请保留此前完成的事项，现在只要查看我的优惠券。'
    orchestrator_fakes.decision_model.result=model_result('out_of_scope',.51)
    orchestrator_fakes.fallback_model.result=model_result('coupon',.9)

    decision=orchestrator_fakes.orchestrator.decide(original)

    assert decision.intent=='coupon'
    assert orchestrator_fakes.decision_model.last_query=='查看我的优惠券。'
    assert orchestrator_fakes.fallback_model.last_query=='查看我的优惠券。'


@pytest.mark.parametrize('query',['保留已经完成的结果，这次只需要','先保留结果，然后查询退款','查询退款，保留已经完成的结果'])
def test_incomplete_or_nonleading_control_text_is_not_removed(orchestrator_fakes,query):
    """缺少业务焦点、非审核结构或位于句尾的控制文字保持原样，避免任意子串裁剪改变意图。"""
    orchestrator_fakes.decision_model.result=model_result('refund_after_sale',.9)

    orchestrator_fakes.orchestrator.decide(query)

    assert orchestrator_fakes.decision_model.last_query==query

