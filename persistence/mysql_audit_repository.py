import json
from collections.abc import Mapping

from sqlalchemy import text

from intent.models import IntentDecision


_INSERT_AUDIT = text(
    """
    INSERT INTO intent_decision_audit (
        trace_id, query_text, final_intent, confidence, scores_json,
        source, fallback_reason, template_version, confidence_threshold,
        margin_threshold, latency_ms, error_message, is_composite,
        complexity_confidence, rule_version, normalized_query,
        cleaning_events_json, lossy_cleanup, execution_mode
    ) VALUES (
        :trace_id, :query_text, :final_intent, :confidence, :scores_json,
        :source, :fallback_reason, :template_version, :confidence_threshold,
        :margin_threshold, :latency_ms, :error_message, :is_composite,
        :complexity_confidence, :rule_version, :normalized_query,
        :cleaning_events_json, :lossy_cleanup, :execution_mode
    )
    """
)


class MySqlAuditRepository:
    """将统一意图决策结果写入 intent_decision_audit 表。"""

    def __init__(self, session):
        """注入 SQLAlchemy Session 或兼容 execute/commit 的测试会话。"""
        self._session = session

    def record(
        self,
        decision: IntentDecision,
        query: str,
        metadata: Mapping[str, object],
    ) -> None:
        """使用参数化 SQL 写入一次不可变的意图决策审计记录。"""
        # 将分数序列化为 JSON，保留中文输入并避免拼接用户内容造成 SQL 注入风险。
        params = {
            "trace_id": decision.trace_id,
            "query_text": query,
            "final_intent": decision.intent,
            "confidence": decision.confidence,
            "scores_json": json.dumps(decision.scores, ensure_ascii=False),
            "source": decision.source,
            "fallback_reason": decision.fallback_reason,
            "template_version": decision.template_version,
            "confidence_threshold": metadata.get("confidence_threshold", 0.70),
            "margin_threshold": metadata.get("margin_threshold", 0.10),
            "latency_ms": decision.latency_ms,
            "error_message": metadata.get("error_message"),
            # 新版仅保存唯一标签；旧列保留历史事实，新写入明确为空，不能伪造复杂度概率。
            "is_composite": None,
            "complexity_confidence": None,
            "rule_version": decision.rule_version,
            "normalized_query": decision.normalized_query,
            # 审计事件是内部固定枚举，使用 UTF-8 JSON 保留中文事件名并保持顺序。
            "cleaning_events_json": json.dumps(
                list(decision.cleaning_events),
                ensure_ascii=False,
            ),
            "lossy_cleanup": decision.lossy_cleanup,
            "execution_mode": decision.execution_mode,
        }

        # 提交事务由仓库负责，数据库异常向编排器上抛，由编排器保证不阻塞路由。
        self._session.execute(_INSERT_AUDIT, params)
        self._session.commit()
