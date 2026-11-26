"""AG08高置信边界拒收：生产装配读取显式策略，依次保留本地、快模型、原重型与范围外。"""

from pathlib import Path
import pytest
import yaml
from intent.models import ModelDecision
from intent.template_loader import load_intent_template
from node.base_node.intentRouterNode import _build_orchestrator
from tests.test_intent_orchestrator import FakeClassifier, FakeAuditRepository

ROOT=Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("label",["faq","coupon","complaint","composite"])
def test_production_boundary_result_uses_original_heavy_fallback(label):
    """即使快模型置信度为1，未经边界验证的标签仍须重型复核，不能直接触发业务动作。"""
    template=load_intent_template(ROOT/"config/intent_templates.yaml")
    fast=FakeClassifier(ModelDecision(label,1.0,{label:1.0,"out_of_scope":0.0}))
    heavy=FakeClassifier(ModelDecision("faq",.95,{"faq":.95,"coupon":.05}))
    router=_build_orchestrator(audit_repository=FakeAuditRepository(),local_classifier=FakeClassifier(),model_dependencies=(template,fast,heavy))
    decision=router.decide("如何查看优惠券", "route-guard-test")
    assert decision.intent=="faq"
    assert decision.source=="router_fallback"
    assert decision.fallback_reason=="knowledge_boundary_unverified"
    assert fast.calls==heavy.calls==1


def test_unrestricted_intent_and_approved_local_rule_keep_original_short_circuit():
    """不扩大到所有标签；本地确定性规则命中时依然不访问任何模型。"""
    template=load_intent_template(ROOT/"config/intent_templates.yaml")
    fast=FakeClassifier(ModelDecision("store_info",.95,{"store_info":.95,"faq":.05}));heavy=FakeClassifier()
    router=_build_orchestrator(audit_repository=FakeAuditRepository(),local_classifier=FakeClassifier(),model_dependencies=(template,fast,heavy))
    assert router.decide("查询门店地址").source=="decision_model"
    assert heavy.calls==0
    local=FakeClassifier(ModelDecision("greeting",1.0,{"greeting":1.0}))
    router=_build_orchestrator(audit_repository=FakeAuditRepository(),local_classifier=local,model_dependencies=(template,fast,heavy))
    assert router.decide("你好").intent=="greeting"
    assert fast.calls==1 and heavy.calls==0


def test_guarded_result_does_not_restore_fast_choice_when_heavy_fails():
    """重型依赖失败时按原范围外兜底，不能重新启用已经拒收的快模型结果。"""
    template=load_intent_template(ROOT/"config/intent_templates.yaml")
    fast=FakeClassifier(ModelDecision("complaint",.99,{"complaint":.99,"faq":.01}))
    heavy=FakeClassifier(error=TimeoutError("合成超时"))
    router=_build_orchestrator(audit_repository=FakeAuditRepository(),local_classifier=FakeClassifier(),model_dependencies=(template,fast,heavy))
    assert router.decide("解释投诉流程").intent=="out_of_scope"
    assert fast.calls==heavy.calls==1


@pytest.mark.parametrize("value",["faq",["不存在"],["faq","faq"]])
def test_invalid_guard_configuration_fails_loading(tmp_path,value):
    """拼写错误、重复或标量配置不能静默关闭已声明的保守策略。"""
    raw=yaml.safe_load((ROOT/"config/intent_templates.yaml").read_text("utf-8"))
    raw["models"]["decision"]["require_fallback_intents"]=value
    path=tmp_path/"invalid.yaml";path.write_text(yaml.safe_dump(raw,allow_unicode=True),"utf-8")
    with pytest.raises(ValueError,match="require_fallback_intents"):
        load_intent_template(path)
