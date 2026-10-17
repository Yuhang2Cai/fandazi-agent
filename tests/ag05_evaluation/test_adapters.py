"""AG05 四层诊断适配器的输入边界与权威来源测试。"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from intent.models import IntentDecision
from tests.ag05_evaluation.adapters import AdapterViolation, adapt_capture, project_turn
from tests.ag05_evaluation.corpus import load_corpus_bundle


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "ag05-end-to-end"


@pytest.fixture(scope="module")
def first_scenario() -> dict:
    """加载首条开发场景，输入已由 AG05-01 校验。"""
    bundle, _ = load_corpus_bundle(FIXTURE_ROOT / "manifest.yaml")
    return bundle["development"][0]


def _contains_forbidden_key(value: object) -> bool:
    """递归确认生产请求没有 gold 或预期输出字段。"""
    if isinstance(value, dict):
        return any(
            key in {"expected", "gold", "gold_source"} or _contains_forbidden_key(nested)
            for key, nested in value.items()
        )
    if isinstance(value, list):
        return any(_contains_forbidden_key(item) for item in value)
    return False


def test_projected_turn_contains_only_raw_input_and_synthetic_scope(first_scenario: dict) -> None:
    """投给生产链路的请求只能含原始文本和合成作用域，不能携带期望答案。"""
    projected = project_turn(first_scenario, first_scenario["turns"][0])
    assert projected.evaluation_id == first_scenario["scenario_id"]
    assert projected.request["query"] == first_scenario["turns"][0]["content"]
    assert _contains_forbidden_key(projected.request) is False


@pytest.mark.parametrize("field", ["expected", "gold", "gold_source"])
def test_capture_rejects_gold_control_fields(first_scenario: dict, field: str) -> None:
    """采集诊断若混入 gold 控制字段必须失败，不能进入评分观察。"""
    capture = _valid_capture(first_scenario)
    capture[field] = {"intent": "greeting"}
    with pytest.raises(AdapterViolation) as captured:
        adapt_capture(capture, allowed_tools=())
    assert captured.value.code == "gold_in_capture"


def _valid_capture(scenario: dict) -> dict:
    """构造来自组件字段的最小只读诊断，不包含任何业务执行。"""
    decision = IntentDecision(
        intent="greeting",
        confidence=1.0,
        scores={"greeting": 1.0},
        source="local_rule",
        fallback_reason=None,
        template_version="group-buying-intent-v1",
        latency_ms=1,
        trace_id="trace-adapter",
    )
    return {
        "intent_decision": decision,
        "context": {"objects": [], "constraints": [], "corrections": [], "pending": []},
        "task": {
            "taskId": scenario["actors"]["task_ref"],
            "runId": scenario["actors"]["run_ref"],
            "status": "running",
            "actionVersion": 1,
            "effectVersion": 0,
            "executionGeneration": 1,
        },
        "goals": [
            {
                "goalId": scenario["actors"]["goal_refs"][0],
                "status": "running",
                "goalRevision": 1,
                "planRevision": 1,
                "effectVersion": 0,
            }
        ],
        "tool_events": [],
        "business": {"source": "spring_readback", "delta": {"orders": 0, "refunds": 0, "complaints": 0}},
    }


def test_capture_preserves_routing_source_and_all_versions(first_scenario: dict) -> None:
    """诊断必须保留真实路由来源及 task/goal 版本，不能重建第二份状态。"""
    result = adapt_capture(_valid_capture(first_scenario), allowed_tools=())
    assert result["route"]["source"] == "local_rule"
    assert result["route"]["intent"] == "greeting"
    assert result["task"]["actionVersion"] == 1
    assert result["task"]["executionGeneration"] == 1
    assert result["goals"][0]["goalRevision"] == 1
    assert result["goals"][0]["planRevision"] == 1


def test_capture_returns_deeply_isolated_fact_lists(first_scenario: dict) -> None:
    """修改适配输出不能反向篡改生产诊断快照。"""
    capture = _valid_capture(first_scenario)
    capture["context"]["constraints"] = [{"field": "city", "value": "synthetic-city"}]
    result = adapt_capture(capture, allowed_tools=())
    result["context"]["constraints"][0]["value"] = "changed"
    assert capture["context"]["constraints"][0]["value"] == "synthetic-city"


def test_capture_rejects_tool_authorization_expansion(first_scenario: dict) -> None:
    """适配器不能把未授权工具事件变成合法调用。"""
    capture = _valid_capture(first_scenario)
    capture["tool_events"] = [{"name": "submit_complaint", "status": "completed"}]
    with pytest.raises(AdapterViolation) as captured:
        adapt_capture(capture, allowed_tools=("query_faq",))
    assert captured.value.code == "tool_outside_authority"


@pytest.mark.parametrize("source", ["model_response", "assistant_text", "planner_guess"])
def test_capture_rejects_model_text_as_business_fact(first_scenario: dict, source: str) -> None:
    """业务差异只能来自 Spring/MySQL 原生回读，模型或文案不能成为事实。"""
    capture = _valid_capture(first_scenario)
    capture["business"]["source"] = source
    with pytest.raises(AdapterViolation) as captured:
        adapt_capture(capture, allowed_tools=())
    assert captured.value.code == "untrusted_business_source"
