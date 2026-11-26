"""六类受控故障注入：证明真实编排分支，不计入在线准确率或正常耗时。"""
from dataclasses import dataclass
import pytest
from intent.decision_model_adapter import InvalidModelOutput
from intent.models import ModelDecision
from intent.orchestrator import IntentDecisionOrchestrator
from intent.policy import DecisionPolicy


@dataclass
class Boundary:
    """受控模型边界只统计调用，生产编排与策略使用真实实现。"""
    result: ModelDecision | None = None
    error: Exception | None = None
    calls: int = 0
    last_failure_reason: str = "exact_rule_miss"
    def classify(self, query):
        """记录一次调用，按场景返回固定输出或抛出可定位异常。"""
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


class Audit:
    """审计替身不连接数据库，单独证明审计故障不影响路由。"""
    def __init__(self, fail=False):
        """控制本测试是否模拟数据库不可用。"""
        self.fail=fail
    def record(self, decision, query, metadata):
        """仅在指定场景失败，不产生真实审计或业务写入。"""
        if self.fail:
            raise RuntimeError("受控审计故障")


@pytest.mark.parametrize("scenario,result,error,reason", [
    ("low_confidence",ModelDecision("composite",.79,{"composite":.79,"faq":.21}),None,"low_confidence"),
    ("small_margin",ModelDecision("composite",.90,{"composite":.90,"faq":.85}),None,"ambiguous_scores"),
    ("missing_candidates",ModelDecision("composite",.95,{"composite":.95}),None,"insufficient_candidates"),
    ("invalid_output",None,InvalidModelOutput("受控非法候选"),"invalid_output"),
    ("decision_timeout",None,TimeoutError("受控第二层超时"),"decision_model_error"),
    ("final_failure",None,TimeoutError("受控第二层超时"),"router_fallback_error"),
])
def test_six_controlled_fault_paths(scenario,result,error,reason):
    """低分或异常不能绕过重型直达 DAG；第三层也失败时只能返回范围外。"""
    local=Boundary()
    fast=Boundary(result,error)
    heavy=Boundary(ModelDecision("composite",.92,{"composite":.92,"faq":.08}),RuntimeError("受控第三层失败") if scenario=="final_failure" else None)
    router=IntentDecisionOrchestrator(local,fast,heavy,DecisionPolicy(.8,.1),Audit(),"intent13-fault-v1")
    decision=router.decide("合成复合目标")
    assert local.calls==fast.calls==heavy.calls==1
    assert decision.fallback_reason==reason
    assert decision.intent==("out_of_scope" if scenario=="final_failure" else "composite")
    assert decision.source==("fallback" if scenario=="final_failure" else "router_fallback")
    assert not hasattr(decision,"is_composite")


def test_audit_failure_keeps_single_label_route():
    """路由结果先确定，审计故障只追加诊断，不能把复合请求改为其他类别。"""
    fast=Boundary(ModelDecision("composite",.9,{"composite":.9,"faq":.1}))
    router=IntentDecisionOrchestrator(Boundary(),fast,Boundary(),DecisionPolicy(.8,.1),Audit(True),"intent13-fault-v1")
    result=router.decide("合成复合目标")
    assert result.intent=="composite" and result.audit_error=="受控审计故障"
