"""编排团购整句规则、快模型、重型模型与最终范围外兜底。

公开接口为 IntentDecisionOrchestrator.decide(query, trace_id=None, context_supplier=None)，返回 IntentDecision。
本模块依赖注入的分类器、DecisionPolicy 和审计仓库；不初始化工具或生成业务执行计划。
"""


# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import recorder,traced_invoke
import time
import uuid
from dataclasses import replace
from typing import Any

from intent.models import IntentDecision, ModelDecision
from intent.policy import DecisionPolicy
from intent.control_focus import focus_business_request
from utils.logger_handler import logger


class IntentDecisionOrchestrator:
    """按固定顺序编排本地规则、决策模型和重型兜底模型。"""

    def __init__(
        self,
        local_classifier: Any,
        decision_model: Any,
        fallback_model: Any,
        policy: DecisionPolicy,
        audit_repository: Any,
        template_version: str,
    ):
        """注入各层分类器、置信度策略和审计仓库。"""
        if not template_version.strip():
            raise ValueError("template_version 不能为空")
        self._local_classifier = local_classifier
        self._decision_model = decision_model
        self._fallback_model = fallback_model
        self._policy = policy
        self._audit_repository = audit_repository
        self._template_version = template_version

    def decide(self, query: str, trace_id: str | None = None, context_supplier=None) -> IntentDecision:
        """接收原始 query 和可选 trace_id，返回唯一团购标签及路由审计元数据。

        规则未命中、有损清洗或配置不可用均进入快模型；低置信度、候选不足、
        候选分差不足或非法输出进入重型。重型也失败时返回 out_of_scope，审计故障不阻塞。
        context_supplier 可选，仅规则未命中后调用一次；所需来源失败抛稳定异常，
        由业务引擎澄清，不能把不完整上下文当普通模型异常再猜意图。
        """
        started_at = time.perf_counter()
        resolved_trace_id = trace_id or str(uuid.uuid4())
        # 新服务处理本人订单和售后，日志只保留链路与输入长度，避免把用户正文写入通用日志。
        logger.info("意图识别开始 trace_id=%s query_length=%s", resolved_trace_id, len(query) if isinstance(query, str) else 0)

        # 第一层只处理人工审核的整句规则；命中后直接返回，避免无意义的模型调用。
        logger.info("第一层本地规则开始匹配 trace_id=%s", resolved_trace_id)
        with recorder.span("route.local",resolved_trace_id):
            local_result = self._local_classifier.classify(query)
        if local_result is not None:
            logger.info(
                "第一层本地规则匹配成功 trace_id=%s intent=%s confidence=%.2f rule_version=%s cleaning_events=%s",
                resolved_trace_id,
                local_result.intent,
                local_result.confidence,
                local_result.rule_version,
                local_result.cleaning_events,
            )
            return self._finish(
                query=query,
                result=local_result,
                source="local_rule",
                fallback_reason=None,
                trace_id=resolved_trace_id,
                started_at=started_at,
            )

        # 读取本地分类器提供的稳定失败原因，后续模型成功时也保留到审计记录中。
        fallback_reason = getattr(
            self._local_classifier,
            "last_failure_reason",
            "exact_rule_miss",
        )
        if fallback_reason not in {
            "empty_input",
            "lossy_cleanup",
            "exact_rule_miss",
            "local_rule_unavailable",
            "human_approval_required",
        }:
            fallback_reason = "exact_rule_miss"
        logger.info(
            "第一层本地规则匹配失败 trace_id=%s reason=%s detail=%s，进入第二层",
            resolved_trace_id,
            fallback_reason,
            self._local_failure_detail(fallback_reason),
        )

        # 本地整句未命中后才读取上下文。同一次快/重判断共享该对象，不能在兜底换快照。
        context=None
        if context_supplier is not None:
            try:context=context_supplier()
            except Exception as error:
                from conversation.session import ContextUnavailable
                raise ContextUnavailable('所需上下文暂不可用，请重新选择对象') from error

        # 第一层始终核对完整原句；只有未命中后，才把锚定任务控制前缀后的连续业务子句
        # 交给两层模型。审计、任务管理和最终解释仍使用 query，不能把焦点冒充用户原文。
        model_query=focus_business_request(query)
        if model_query!=query:
            logger.info('任务控制前缀已隔离 trace_id=%s focus_length=%s',resolved_trace_id,len(model_query))

        # 第二层负责快速细粒度判断；模型异常和非法结果都转成稳定回退原因。
        try:
            logger.info("第二层决策模型开始匹配 trace_id=%s", resolved_trace_id)
            decision_result = (traced_invoke("model.decision",self._decision_model.classify,model_query) if context is None
                               else traced_invoke("model.decision",self._decision_model.classify,model_query,context=context))
            if decision_result is None:
                raise ValueError("决策模型返回空结果")
            accepted, policy_reason = self._policy.evaluate(decision_result)
            if accepted:
                logger.info(
                    "第二层决策模型匹配成功 trace_id=%s intent=%s confidence=%.2f scores=%s",
                    resolved_trace_id,
                    decision_result.intent,
                    decision_result.confidence,
                    self._score_summary(decision_result),
                )
                return self._finish(
                    query=query,
                    result=decision_result,
                    source="decision_model",
                    fallback_reason=fallback_reason,
                    trace_id=resolved_trace_id,
                    started_at=started_at,
                    context=context,
                )
            fallback_reason = policy_reason or "invalid_output"
            logger.warning(
                "第二层决策模型匹配失败 trace_id=%s reason=%s intent=%s confidence=%.2f scores=%s，进入第三层",
                resolved_trace_id,
                fallback_reason,
                decision_result.intent,
                decision_result.confidence,
                self._score_summary(decision_result),
            )
        except Exception as exc:
            from conversation.session import ContextUnavailable
            if isinstance(exc,ContextUnavailable):raise
            # 模型服务异常不能冒泡到图执行器，具体错误只用于审计和排障。
            fallback_reason = self._decision_error_reason(exc)
            logger.warning(
                "第二层决策模型匹配失败 trace_id=%s reason=%s error_type=%s error=%s，进入第三层",
                resolved_trace_id,
                fallback_reason,
                type(exc).__name__,
                '模型调用或结构校验失败',
            )

        # 第三层复用原重型模型；它是最后一次业务意图判断机会。
        try:
            logger.info(
                "第三层重型模型开始匹配 trace_id=%s previous_reason=%s",
                resolved_trace_id,
                fallback_reason,
            )
            fallback_result = (traced_invoke("model.fallback",self._fallback_model.classify,model_query) if context is None
                               else traced_invoke("model.fallback",self._fallback_model.classify,model_query,context=context))
            if fallback_result is None:
                raise ValueError("重型模型返回空结果")
            logger.info(
                "第三层重型模型匹配成功 trace_id=%s intent=%s confidence=%.2f scores=%s",
                resolved_trace_id,
                fallback_result.intent,
                fallback_result.confidence,
                self._score_summary(fallback_result),
            )
            if fallback_result.confidence <= 0:
                logger.warning(
                    "第三层重型模型置信度异常 trace_id=%s confidence=%.2f intent=%s",
                    resolved_trace_id,
                    fallback_result.confidence,
                    fallback_result.intent,
                )
            return self._finish(
                query=query,
                result=fallback_result,
                source="router_fallback",
                fallback_reason=fallback_reason,
                trace_id=resolved_trace_id,
                started_at=started_at,
                context=context,
            )
        except Exception as exc:
            from conversation.session import ContextUnavailable
            if isinstance(exc,ContextUnavailable):raise
            # 第三层也失败时，返回明确的范围外意图，防止错误结果继续路由。
            logger.error(
                "第三层重型模型匹配失败 trace_id=%s reason=router_fallback_error error_type=%s error=%s，进入最终兜底",
                resolved_trace_id,
                type(exc).__name__,
                '模型调用或结构校验失败',
            )
            return self._finish(
                query=query,
                result=ModelDecision(
                    intent="out_of_scope",
                    confidence=0.0,
                    scores={"out_of_scope": 1.0},
                ),
                source="fallback",
                fallback_reason="router_fallback_error",
                trace_id=resolved_trace_id,
                started_at=started_at,
                context=context,
            )

    @staticmethod
    def _score_summary(result: ModelDecision) -> str:
        """只记录候选分数摘要，避免日志内容过长。"""
        ordered_scores = sorted(
            result.scores.items(),
            key=lambda item: item[1],
            reverse=True,
        )[:3]
        return ",".join(f"{label}:{score:.2f}" for label, score in ordered_scores)

    def _finish(
        self,
        query: str,
        result: ModelDecision,
        source: str,
        fallback_reason: str | None,
        trace_id: str,
        started_at: float,
        context=None,
    ) -> IntentDecision:
        """构造统一结果、写入审计，并将审计异常降级为结果字段。"""
        # 在审计前固定本次调用总耗时，使各层结果可以直接横向比较。
        decision = IntentDecision(
            intent=result.intent,
            confidence=result.confidence,
            scores=dict(result.scores),
            source=source,
            fallback_reason=fallback_reason,
            template_version=self._template_version,
            latency_ms=max(0, int((time.perf_counter() - started_at) * 1000)),
            trace_id=trace_id,
            rule_version=result.rule_version,
            normalized_query=result.normalized_query,
            cleaning_events=result.cleaning_events,
            lossy_cleanup=result.lossy_cleanup,
        )

        try:
            # 原句仍写原字段；固定版本与解析来源只作为可追溯引用，不把补全句冒充用户输入。
            metadata={"confidence_threshold":self._policy.confidence_threshold,"margin_threshold":self._policy.margin_threshold}
            if context is not None and hasattr(context,'audit_reference'):
                metadata['context_reference']=context.audit_reference()
            # 审计使用独立存储，失败时只影响可观测性，不影响已经得到的路由结果。
            self._audit_repository.record(
                decision,
                query,
                metadata,
            )
        except Exception as exc:
            logger.error(
                "意图审计写入失败 trace_id=%s error_type=%s error=%s，保留路由结果继续返回",
                trace_id,
                type(exc).__name__,
                str(exc),
            )
            return replace(decision, audit_error=str(exc))
        logger.info(
            "意图识别完成 trace_id=%s intent=%s source=%s latency_ms=%s",
            trace_id,
            decision.intent,
            decision.source,
            decision.latency_ms,
        )
        return decision

    @staticmethod
    def _decision_error_reason(error: Exception) -> str:
        """将第二层异常归一为审计可统计的稳定原因。"""
        error_name = type(error).__name__
        if error_name in {"InvalidModelOutput", "ValueError", "TypeError", "KeyError"}:
            return "invalid_output"
        return "decision_model_error"

    @staticmethod
    def _local_failure_detail(reason: str) -> str:
        """将第一层稳定原因转换为可读日志，不记录用户原文或敏感参数。"""
        return {
            "empty_input": "输入为空或清洗后为空",
            "lossy_cleanup": "清洗可能改变业务语义",
            "exact_rule_miss": "规范化整句未命中审核规则",
            "local_rule_unavailable": "本地规则配置不可用",
            "human_approval_required": "千级规则未获有效人工审批，仅作影子匹配",
        }.get(reason, "本地规则未命中")

