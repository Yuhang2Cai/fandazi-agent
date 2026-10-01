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
    failure_reason: str = "exact_rule_miss"

    def classify(self, query: str) -> ModelDecision | None:
        """记录一次调用后返回结果或抛出预设异常。"""
        self.calls += 1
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
        scores={intent: confidence, "faq": max(0.0, confidence - 0.30)},
    )


def composite_model_result(intent: str, confidence: float) -> ModelDecision:
    """构造复合请求结果，验证复杂状态能从模型层传到统一结果。"""
    return ModelDecision(
        intent=intent,
        confidence=confidence,
        scores={intent: confidence, "faq": max(0.0, confidence - 0.30)},
        is_composite=True,
        complexity_confidence=0.92,
    )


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

    assert decision.is_composite is True
    assert decision.complexity_confidence == 0.92


def test_local_failure_reason_is_preserved_for_second_layer(orchestrator_fakes):
    """第一层失败原因应保留到第二层成功结果，方便按原因统计路由质量。"""
    orchestrator_fakes.local.failure_reason = "lossy_cleanup"
    orchestrator_fakes.decision_model.result = model_result("faq", 0.90)

    decision = orchestrator_fakes.orchestrator.decide("你好请问 https://example.com")

    assert decision.source == "decision_model"
    assert decision.fallback_reason == "lossy_cleanup"

