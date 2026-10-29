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

    # 第十三类直接进入 DAG Planner；没有另一个主意图，目标由原文规划。
    # 意图节点只决定入口，不生成计划，避免把分类职责和工具编排职责混在一起。
    execution_mode = decision.execution_mode
    if decision.intent == "composite":
        route_target = "dag_planner_node"
    update: dict[str, Any] = {
        "current_intent": legacy_intent,
        "fine_intent": decision.intent,
        "intent_confidence": decision.confidence,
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
        "意图路由完成 intent=%s source=%s goto=%s confidence=%.2f fallback_reason=%s audit_error=%s",
        decision.intent,
        decision.source,
        command.goto,
        decision.confidence,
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


def _build_heavy_http_client(task_model_limits: bool = False) -> Any:
    """构造重型分类专用同步连接池，只接受显式 ``MODEL_HTTP_PROXY``。

    开发机和部署环境中的通用 ``HTTP_PROXY`` / ``HTTPS_PROXY`` 可能指向不适合长模型
    请求的代理；继承它们会让同一批次随机断链。这里与任务模型传输保持同一边界：
    默认直连，只有部署显式配置的模型代理生效。连接异常仍直接上抛，不重试请求。
    """
    import httpx
    from service.telemetry import model_request_hook
    # 同步分类线程复制请求上下文，过期后不得再启动第二层或兜底模型HTTP尝试。
    from service.request_deadline import limit_http_timeout

    # 新任务保持已有25秒网络上限；历史入口保留 OpenAI 客户端默认的600秒等待。
    timeout = 25 if task_model_limits else 600
    proxy = os.getenv("MODEL_HTTP_PROXY") or None
    from service.sync_deadline import protect_sync_client
    client = httpx.Client(
        timeout=timeout,
        trust_env=False,
        proxy=proxy,
        # 多轮会话间隔常超过 httpx 默认5秒；保留连接可减少重复握手，同时失效连接
        # 仍由连接池正常淘汰，不在失败后重放当前用户请求。
        limits=httpx.Limits(keepalive_expiry=120),
        # 只统计客户端实际经过的发送，不能将wrapper调用数当作隐藏重试数量。
        event_hooks={'request':[limit_http_timeout,model_request_hook]},
    )
    # 同一池内复用连接仍按每次网络读写检查当前请求余额，阻止持续滴流续期。
    try:
        return protect_sync_client(client)
    except BaseException:
        client.close()
        raise


def _build_model_dependencies(task_model_limits: bool = False) -> tuple[Any, Any, Any]:
    """构造一套可在服务生命周期内复用的分类模板、决策适配器和重型适配器。

    参数 ``task_model_limits`` 只选择已有的新任务有界传输或历史默认传输。返回对象不
    缓存用户输入、模型响应或审计会话；复用仅让底层 HTTP 客户端继续使用连接池。每次
    ``classify`` 仍发送一次当前原请求，超时和连接异常也不会在本函数中自动重试。
    """
    # 模板与两个模型适配器必须作为同一组创建，避免运行期间配置变化让快、重模型看到
    # 不同标签目录。服务装配会分别缓存有界和历史两组，不能混用各自超时策略。
    project_root = Path(__file__).resolve().parents[2]
    template = load_intent_template(project_root / "config" / "intent_templates.yaml")

    # 第二层使用 TypeSafe 决策模型；构造客户端本身不发送请求，真实调用发生在 classify。
    from typesafe_sdk import TypeSafeClient

    # 新受理曾在网关110秒返回后继续分类数分钟；SDK隐藏重试不能延长本轮任务受理。
    # 超时为网络阶段等待上限，不冒充完整多模型请求的端到端总时限。
    decision_options = {}
    heavy_options = {}
    if task_model_limits:
        from typesafe_sdk import RetryPolicy

        decision_options = dict(timeout=8, retry=RetryPolicy(max_retries=0))
        heavy_options = dict(timeout=25, max_retries=0)
    from service.sync_deadline import protect_typesafe_client
    decision_client = protect_typesafe_client(TypeSafeClient(
        api_key=os.environ["DASHSCOPE_API_KEY"],
        base_url="https://ws-9h27jfsn38izuj2y.cn-beijing.maas.aliyuncs.com/compatible-mode",
        **decision_options,
    ))
    decision_model = DecisionModelAdapter(decision_client, template)

    # 第三层复用现有 Qwen 兼容模型和严格 JSON 适配器；共享实例只复用连接，不复用答案。
    from langchain_openai import ChatOpenAI

    heavy_http=None
    try:
        heavy_http=_build_heavy_http_client(task_model_limits)
        fallback_model = RouterFallbackAdapter(ChatOpenAI(
            model=QWEN_NAME,
            # 十三类入口是离散决策，同一原文必须稳定复现；关闭采样可避免单目标与
            # composite 在重复批次间漂移。回复和规划模型继续使用各自独立温度。
            temperature=0,
            openai_api_key=QWEN_KEY,
            openai_api_base=QWEN_URL,
            streaming=False,
            http_client=heavy_http,
            **heavy_options,
        ),template)
    except BaseException:
        # 返回三元组之前尚无服务owner接管；第二阶段失败须清理先前TypeSafe与重型池。
        # 清理异常只记录类型，不能覆盖原初始化失败，更不能重试模型构造或发送用户请求。
        for resource in (heavy_http,decision_client):
            close=getattr(resource,'close',None)
            if close is None:continue
            try:close()
            except Exception as error:logger.error('分类初始化资源回收失败 type=%s',type(error).__name__)
        raise
    return template, decision_model, fallback_model


def _build_orchestrator(
    audit_repository: Any | None = None,
    confidence_threshold: float | None = None,
    local_classifier: Any | None = None,
    task_model_limits: bool = False,
    model_dependencies: tuple[Any, Any, Any] | None = None,
) -> IntentDecisionOrchestrator:
    """根据环境组装原三层分类；task_model_limits仅缩短2.2受理的网络等待与重试。

    旧节点、实验及2.0/2.1调用默认不传该标记，保留原客户端配置。新任务传输
    异常仍按既有第二层到第三层、最后out_of_scope兜底，不改标签、提示或阈值。
    ``model_dependencies`` 仅供生产服务复用同模式连接；省略时保持离线调用原装配行为。
    """
    if model_dependencies is None:
        template, decision_model, fallback_model = _build_model_dependencies(task_model_limits)
    else:
        # 注入必须是完整同源三元组，禁止只换某一层后让提示词、模型或传输边界漂移。
        if not isinstance(model_dependencies, tuple) or len(model_dependencies) != 3:
            raise ValueError("分类模型依赖必须包含模板、决策适配器和重型适配器")
        template, decision_model, fallback_model = model_dependencies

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
            require_fallback_intents=template.models["decision"].require_fallback_intents,
        ),
        audit_repository=audit_repository,
        template_version=template.version,
    )

