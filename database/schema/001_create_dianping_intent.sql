-- 创建独立的意图识别审计数据库，不写入手机 Agent 的业务库。
CREATE DATABASE IF NOT EXISTS dianping_intent
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE dianping_intent;

-- 每次意图决策只写入一条审计记录，保存模型结果和回退链路。
CREATE TABLE IF NOT EXISTS intent_decision_audit (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  trace_id CHAR(36) NOT NULL,
  query_text TEXT NOT NULL,
  final_intent VARCHAR(64) NOT NULL,
  confidence DECIMAL(6,5) NOT NULL,
  scores_json JSON NOT NULL,
  source VARCHAR(32) NOT NULL,
  fallback_reason VARCHAR(64) NULL,
  template_version VARCHAR(32) NOT NULL,
  confidence_threshold DECIMAL(6,5) NOT NULL,
  margin_threshold DECIMAL(6,5) NOT NULL,
  latency_ms INT UNSIGNED NOT NULL,
  error_message TEXT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_intent_audit_trace_id (trace_id),
  KEY idx_intent_audit_intent (final_intent),
  KEY idx_intent_audit_created_at (created_at)
) ENGINE=InnoDB;
