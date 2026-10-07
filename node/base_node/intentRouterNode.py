"""将团购三层分类结果接入当前 LangGraph，保持旧整数路由状态兼容。

本节点依赖共享模板和 IntentDecisionOrchestrator；只决定固定回复、聊天、业务子图
或 DAG 入口，不执行团购工具。新服务可直接消费细粒度结果，工具由服务层负责接入。
"""

import os
from pathlib import Path
from typing import Any, Literal

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from intent.decision_model_adapter import DecisionModelAdapter
from intent.local_rules import LocalRuleClassifier
from intent.models import IntentDecision
from intent.orchestrator import IntentDecisionOrchestrator
from intent.policy import DecisionPolicy
from intent.router_fallback_adapter import RouterFallbackAdapter
from intent.template_loader import load_intent_template
from states.QueryState import QueryState
from utils.envUtils import (
    DB_PASSWORD,
    DB_URL,
    DB_USERNAME,
    QWEN_KEY,
    QWEN_NAME,
    QWEN_URL,
)
from utils.logger_handler import logger


# 九个团购业务目标进入当前业务入口；问候、闲聊与范围外另有稳定分支。
BUSINESS_INTENTS = {
    "store_recommendation",
    "deal_recommendation",
    "store_info",
    "review_query",
    "group_buy_order",
    "coupon",
    "refund_after_sale",
    "complaint",
    "faq",
}

_orchestrator: IntentDecisionOrchestrator | None = None


def command_from_decision(
    decision: IntentDecision,
    query: str,
) -> Command[Literal["ChatNode", "sub_graph", "FixedResponseNode", "dag_planner_node"]]:
    """接收 decision 和本轮 query，返回含团购 fine_intent 的 Command。

    非复合业务进入现有业务入口，复合目标进入 Planner；不构造计划或访问外部资源。
    """
    # 先保留旧整数意图，确保现有业务子节点仍能读取 current_intent。
    if decision.intent == "greeting":
        legacy_intent = 2
        route_target = "FixedResponseNode"
    elif decision.intent in BUSINESS_INTENTS:
        legacy_intent = 1
        route_target = "sub_graph"
    else:
        legacy_intent = 0
        route_target = "ChatNode"

    # 复合请求优先进入 DAG Planner；主意图保留在状态中，供 Planner 作为只读上下文使用。
    # 意图节点只决定入口，不生成计划，避免把分类职责和工具编排职责混在一起。
    execution_mode = "dag" if decision.is_composite else "single_intent"
    if decision.is_composite:
        route_target = "dag_planner_node"
    update: dict[str, Any] = {
        "current_intent": legacy_intent,
        "fine_intent": decision.intent,
        "intent_confidence": decision.confidence,
        "is_composite": decision.is_composite,
        "complexity_confidence": decision.complexity_confidence,
        "execution_mode": execution_mode,
        "intent_source": decision.source,
        "intent_template_version": decision.template_version,
        "intent_trace_id": decision.trace_id,
        "intent_rule_version": decision.rule_version,
        "intent_normalized_query": decision.normalized_query,
        "intent_cleaning_events": decision.cleaning_events,
        "intent_lossy_cleanup": decision.lossy_cleanup,
    }
    if decision.audit_error:
        update["intent_audit_error"] = decision.audit_error

    # ChatNode 依赖 HumanMessage 作为本轮用户输入，业务和固定回复分支不需要追加。
    if route_target == "ChatNode":
        update["messages"] = [HumanMessage(content=query)]

    return Command(update=update, goto=route_target)


def router_node(query_state: QueryState) -> Command:
    """调用三层意图编排器，并将结果接入现有 LangGraph 分支。"""
    logger.info("开始执行 intent_router_node 节点")
    query = query_state["query"]
    decision = _get_orchestrator().decide(
        query,
        trace_id=query_state.get("intent_trace_id"),
    )
    command = command_from_decision(decision, query)
    logger.info(
        "意图路由完成 intent=%s source=%s goto=%s confidence=%.2f is_composite=%s complexity_confidence=%.2f fallback_reason=%s audit_error=%s",
        decision.intent,
        decision.source,
        command.goto,
        decision.confidence,
        decision.is_composite,
        decision.complexity_confidence,
        decision.fallback_reason,
        decision.audit_error,
    )
    return command


def _get_orchestrator() -> IntentDecisionOrchestrator:
    """延迟构造生产编排器，避免导入主图时初始化模型和数据库连接。"""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = _build_orchestrator()
    return _orchestrator


def _build_orchestrator(
    audit_repository: Any | None = None,
    confidence_threshold: float | None = None,
    local_classifier: Any | None = None,
) -> IntentDecisionOrchestrator:
    """根据项目环境变量组装本地规则、两个模型适配器和 MySQL 审计。"""
    # 统一读取 YAML，确保节点与离线测试使用同一版本和同一套阈值。
    project_root = Path(__file__).resolve().parents[2]
    template = load_intent_template(project_root / "config" / "intent_templates.yaml")

    # 第二层使用 TypeSafe 决策模型，只有在真正执行请求时才检查 API 配置。
    from typesafe_sdk import TypeSafeClient

    decision_client = TypeSafeClient(
        api_key=os.environ["DASHSCOPE_API_KEY"],
        base_url="https://ws-9h27jfsn38izuj2y.cn-beijing.maas.aliyuncs.com/compatible-mode",
    )
    decision_model = DecisionModelAdapter(decision_client, template)

    # 第三层复用现有的 Qwen 兼容模型，但改由统一 JSON 适配器解析细粒度意图。
    from langchain_openai import ChatOpenAI

    fallback_model = RouterFallbackAdapter(
        ChatOpenAI(
            model=QWEN_NAME,
            temperature=0.1,
            openai_api_key=QWEN_KEY,
            openai_api_base=QWEN_URL,
            streaming=False,
        ),
        template,
    )

    if audit_repository is None:
        # 审计会话采用短生命周期连接，具体数据库异常由编排器降级为 audit_error。
        from sqlalchemy.orm import Session

        from persistence.mysql_audit_repository import MySqlAuditRepository
        from persistence.mysql_connection import create_mysql_engine

        engine = create_mysql_engine(DB_URL, DB_USERNAME, DB_PASSWORD)
        audit_session = Session(engine)
        audit_repository = MySqlAuditRepository(audit_session)

    return IntentDecisionOrchestrator(
        # 生产服务显式注入审批门槛；历史离线实验仍沿原始规则保持控制变量。
        local_classifier=local_classifier if local_classifier is not None else LocalRuleClassifier(),
        decision_model=decision_model,
        fallback_model=fallback_model,
        policy=DecisionPolicy(
            confidence_threshold
            if confidence_threshold is not None
            else template.thresholds.confidence,
            template.thresholds.margin,
        ),
        audit_repository=audit_repository,
        template_version=template.version,
    )

