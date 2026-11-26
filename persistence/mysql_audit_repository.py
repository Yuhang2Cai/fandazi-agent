"""意图审计参数化持久化：默认保留旧结构，显式上下文模式附加可空版本引用。

数据库异常交编排器降级，不阻断路由；新增列由005迁移提供，不能改写历史原句。
"""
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

# 仅有上下文引用的请求使用新增可空列；未启用上下文的旧部署保持原INSERT兼容。
_INSERT_CONTEXT_AUDIT=text(str(_INSERT_AUDIT).replace('lossy_cleanup, execution_mode\n',
    'lossy_cleanup, execution_mode, context_ref_json\n').replace(':lossy_cleanup, :execution_mode\n',
    ':lossy_cleanup, :execution_mode, :context_ref_json\n'))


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
        statement=_INSERT_AUDIT
        if metadata.get('context_reference') is not None:
            from conversation.models import validate_public
            # 引用只能含公开数据，不能借审计扩展字段保存授权或模型原始响应。
            reference=metadata['context_reference'];validate_public(reference)
            params['context_ref_json']=json.dumps(reference,ensure_ascii=False,allow_nan=False)
            statement=_INSERT_CONTEXT_AUDIT
        self._session.execute(statement, params)
        self._session.commit()
