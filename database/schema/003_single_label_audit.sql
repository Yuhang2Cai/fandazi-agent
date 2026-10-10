-- 十三类单标签审计：保留旧记录，新版不再产生独立复杂度字段。
-- 仅调整可空性；旧版仍能写入实际布尔及概率，不能回填历史记录。
USE dianping_intent;
ALTER TABLE intent_decision_audit
  MODIFY COLUMN is_composite BOOLEAN NULL DEFAULT NULL,
  MODIFY COLUMN complexity_confidence DOUBLE NULL DEFAULT NULL;
