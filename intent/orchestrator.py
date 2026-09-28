import time
import uuid
from dataclasses import replace
from typing import Any

from intent.models import IntentDecision, ModelDecision
from intent.policy import DecisionPolicy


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

    def decide(self, query: str, trace_id: str | None = None) -> IntentDecision:
        """执行三层意图识别，并保证审计故障不会阻断最终路由。"""
        started_at = time.perf_counter()
        resolved_trace_id = trace_id or str(uuid.uuid4())

        # 第一层只处理高精度的纯问候；命中后直接返回，避免无意义的模型调用。
        local_result = self._local_classifier.classify(query)
        if local_result is not None:
            return self._finish(
                query=query,
                result=local_result,
                source="local_rule",
                fallback_reason=None,
                trace_id=resolved_trace_id,
                started_at=started_at,
            )

        # 本地规则未命中是进入第二层的稳定原因，后续若成功也保留在审计记录中。
        fallback_reason = "local_miss"

        # 第二层负责快速细粒度判断；模型异常和非法结果都转成稳定回退原因。
        try:
            decision_result = self._decision_model.classify(query)
            if decision_result is None:
                raise ValueError("决策模型返回空结果")
            accepted, policy_reason = self._policy.evaluate(decision_result)
            if accepted:
                return self._finish(
                    query=query,
                    result=decision_result,
                    source="decision_model",
                    fallback_reason=fallback_reason,
                    trace_id=resolved_trace_id,
                    started_at=started_at,
                )
            fallback_reason = policy_reason or "invalid_output"
        except Exception as exc:
            # 模型服务异常不能冒泡到图执行器，具体错误只用于审计和排障。
            fallback_reason = self._decision_error_reason(exc)

        # 第三层复用原重型模型；它是最后一次业务意图判断机会。
        try:
            fallback_result = self._fallback_model.classify(query)
            if fallback_result is None:
                raise ValueError("重型模型返回空结果")
            return self._finish(
                query=query,
                result=fallback_result,
                source="router_fallback",
                fallback_reason=fallback_reason,
                trace_id=resolved_trace_id,
                started_at=started_at,
            )
        except Exception:
            # 第三层也失败时，返回明确的范围外意图，防止错误结果继续路由。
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
            )

    def _finish(
        self,
        query: str,
        result: ModelDecision,
        source: str,
        fallback_reason: str | None,
        trace_id: str,
        started_at: float,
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
        )

        try:
            # 审计使用独立存储，失败时只影响可观测性，不影响已经得到的路由结果。
            self._audit_repository.record(
                decision,
                query,
                {
                    "confidence_threshold": self._policy.confidence_threshold,
                    "margin_threshold": self._policy.margin_threshold,
                },
            )
        except Exception as exc:
            return replace(decision, audit_error=str(exc))
        return decision

    @staticmethod
    def _decision_error_reason(error: Exception) -> str:
        """将第二层异常归一为审计可统计的稳定原因。"""
        error_name = type(error).__name__
        if error_name in {"InvalidModelOutput", "ValueError", "TypeError", "KeyError"}:
            return "invalid_output"
        return "decision_model_error"

