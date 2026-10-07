"""主图 DAG 条件路由测试。

这些测试验证简单请求保持旧路径，复合请求才进入 DAG，并且 Planner 与 Executor 的状态
会被稳定映射到执行、澄清、确认和受控失败分支。
"""

import os

# 主图当前会在导入时构建既有聊天和子图节点；为避免测试依赖本机私密 .env，
# 只为构图阶段提供无效但格式合法的占位配置，测试不会发起任何模型请求。
os.environ.setdefault("QWEN_NAME", "test-model")
os.environ.setdefault("QWEN_KEY", "test-key")
os.environ.setdefault("QWEN_URL", "https://example.invalid/v1")
os.environ.setdefault("EMBEDDING_MODEL", "text-embedding-v1")
os.environ.setdefault("EMBEDDING_KEY", "test-key")

from intent.models import IntentDecision
from graph.main_graph import route_after_dag_execution, route_after_dag_planner
from node.base_node.intentRouterNode import command_from_decision


def _decision(is_composite: bool) -> IntentDecision:
    """构造业务主意图，用于比较简单和复合请求的路由差异。"""
    return IntentDecision(
        intent="store_recommendation",
        confidence=0.92,
        scores={"store_recommendation": 0.92},
        source="decision_model",
        fallback_reason=None,
        template_version="group-buying-intent-v1",
        latency_ms=5,
        trace_id="trace-main-route-001",
        is_composite=is_composite,
        complexity_confidence=0.91,
    )


def test_simple_request_keeps_existing_sub_graph_route():
    """非复合业务请求必须继续进入原有子图，防止单意图调用 DAG Planner。"""
    command = command_from_decision(_decision(False), "推荐一家火锅店")

    assert command.goto == "sub_graph"
    assert command.update["execution_mode"] == "single_intent"


def test_composite_request_routes_to_dag_planner():
    """复合请求应在意图路由后直接进入 DAG Planner 节点。"""
    command = command_from_decision(_decision(True), "推荐火锅店，再查评价")

    assert command.goto == "dag_planner_node"
    assert command.update["execution_mode"] == "dag"


def test_planner_route_distinguishes_valid_plan_and_controlled_failure():
    """有效计划执行，连续校验失败进入澄清节点，不改写用户主意图。"""
    assert route_after_dag_planner({"dag_plan_valid": True}) == "dag_executor_node"
    assert route_after_dag_planner({"dag_plan_valid": False, "dag_error": "invalid"}) == "dag_clarification_node"


def test_executor_route_covers_completed_waiting_and_failed_states():
    """执行完成、等待确认和失败必须路由到各自可控节点。"""
    assert route_after_dag_execution({"dag_execution_result": {"status": "completed"}}) == "response_node"
    assert route_after_dag_execution({"dag_execution_result": {"status": "waiting_confirmation"}}) == "dag_confirmation_node"
    assert route_after_dag_execution({"dag_execution_result": {"status": "failed"}}) == "dag_failure_node"
