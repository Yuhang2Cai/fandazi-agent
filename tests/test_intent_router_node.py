"""验证当前团购意图契约的离线回归，依赖真实模块与受控外部替身。

本次将现行测试输入迁移到团购标签；历史实验脚本和结果保持原版本，不能横向混比。
"""

from dataclasses import replace

import pytest
from langchain_core.messages import HumanMessage

from intent.models import IntentDecision
from node.base_node import intentRouterNode
from node.base_node.intentRouterNode import command_from_decision


def sample_decision(intent: str) -> IntentDecision:
    """构造路由测试所需的统一意图结果。"""
    return IntentDecision(
        intent=intent,
        confidence=0.88,
        scores={intent: 0.88},
        source="decision_model",
        fallback_reason=None,
        template_version="group-buying-intent-v1",
        latency_ms=12,
        trace_id="trace-router-001",
    )


@pytest.mark.parametrize(
    ("intent", "goto", "legacy"),
    [
        ("greeting", "FixedResponseNode", 2),
        ("chitchat", "ChatNode", 0),
        ("out_of_scope", "ChatNode", 0),
        ("store_recommendation", "sub_graph", 1),
        ("deal_recommendation", "sub_graph", 1),
        ("store_info", "sub_graph", 1),
        ("review_query", "sub_graph", 1),
        ("group_buy_order", "sub_graph", 1),
        ("coupon", "sub_graph", 1),
        ("refund_after_sale", "sub_graph", 1),
        ("complaint", "sub_graph", 1),
        ("faq", "sub_graph", 1),
    ],
)
def test_route_mapping(intent, goto, legacy):
    """12 类细粒度意图必须稳定映射到现有三个执行分支。"""
    command = command_from_decision(sample_decision(intent), "用户问题")

    assert command.goto == goto
    assert command.update["current_intent"] == legacy
    assert command.update["fine_intent"] == intent
    assert command.update["intent_confidence"] == 0.88
    assert command.update["intent_source"] == "decision_model"
    assert command.update["intent_template_version"] == "group-buying-intent-v1"
    assert command.update["intent_trace_id"] == "trace-router-001"


def test_chat_route_adds_human_message():
    """聊天分支必须补充 HumanMessage，保持 ChatNode 的上下文输入契约。"""
    command = command_from_decision(sample_decision("chitchat"), "今天心情不好")

    assert command.goto == "ChatNode"
    assert command.update["messages"] == [HumanMessage(content="今天心情不好")]


def test_composite_route_only_marks_dag_mode_without_creating_plan():
    """复合请求只写入 DAG 模式标记，防止意图节点越权生成执行计划。"""
    decision = IntentDecision(
        intent="store_recommendation",
        confidence=0.88,
        scores={"store_recommendation": 0.88},
        source="decision_model",
        fallback_reason=None,
        template_version="group-buying-intent-v1",
        latency_ms=12,
        trace_id="trace-router-composite-001",
        is_composite=True,
        complexity_confidence=0.92,
    )

    command = command_from_decision(decision, "推荐餐厅，再查一下评价")

    assert command.update["execution_mode"] == "dag"
    assert "dag_plan" not in command.update


def test_router_node_uses_orchestrator_result(monkeypatch):
    """路由节点应消费编排器结果，并把细粒度元数据写入状态更新。"""
    decision = sample_decision("group_buy_order")

    class FakeOrchestrator:
        """返回固定结果，避免节点测试调用真实模型。"""

        def decide(self, query: str, trace_id: str | None = None):
            """返回预设订单意图。"""
            assert query == "查看订单"
            return replace(decision, trace_id=trace_id or decision.trace_id)

    monkeypatch.setattr(intentRouterNode, "_orchestrator", FakeOrchestrator())

    command = intentRouterNode.router_node({"query": "查看订单"})

    assert command.goto == "sub_graph"
    assert command.update["fine_intent"] == "group_buy_order"

