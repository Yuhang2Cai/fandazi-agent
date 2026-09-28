-- T06：扩展意图审计字段，只追加结构和索引，不修改或删除历史审计数据。
USE dianping_intent;

DELIMITER $$

CREATE PROCEDURE migrate_002_extend_intent_audit()
BEGIN
  -- 使用 information_schema 判断字段是否存在，使脚本重复执行时保持幂等。
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND column_name = 'is_composite'
  ) THEN
    ALTER TABLE intent_decision_audit
      ADD COLUMN is_composite BOOLEAN NOT NULL DEFAULT FALSE;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND column_name = 'complexity_confidence'
  ) THEN
    ALTER TABLE intent_decision_audit
      ADD COLUMN complexity_confidence DECIMAL(6,5) NOT NULL DEFAULT 1.00000;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND column_name = 'rule_version'
  ) THEN
    ALTER TABLE intent_decision_audit
      ADD COLUMN rule_version VARCHAR(32) NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND column_name = 'normalized_query'
  ) THEN
    ALTER TABLE intent_decision_audit
      ADD COLUMN normalized_query TEXT NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND column_name = 'cleaning_events_json'
  ) THEN
    ALTER TABLE intent_decision_audit
      ADD COLUMN cleaning_events_json JSON NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND column_name = 'lossy_cleanup'
  ) THEN
    ALTER TABLE intent_decision_audit
      ADD COLUMN lossy_cleanup BOOLEAN NOT NULL DEFAULT FALSE;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND column_name = 'execution_mode'
  ) THEN
    ALTER TABLE intent_decision_audit
      ADD COLUMN execution_mode VARCHAR(32) NOT NULL DEFAULT 'single_intent';
  END IF;

  -- 为常用审计筛选字段增加索引；索引存在时不重复创建。
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND index_name = 'idx_intent_audit_source'
  ) THEN
    CREATE INDEX idx_intent_audit_source
      ON intent_decision_audit (source);
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND index_name = 'idx_intent_audit_rule_version'
  ) THEN
    CREATE INDEX idx_intent_audit_rule_version
      ON intent_decision_audit (rule_version);
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema = DATABASE()
      AND table_name = 'intent_decision_audit'
      AND index_name = 'idx_intent_audit_composite'
  ) THEN
    CREATE INDEX idx_intent_audit_composite
      ON intent_decision_audit (is_composite);
  END IF;
END$$

DELIMITER ;

CALL migrate_002_extend_intent_audit();
DROP PROCEDURE migrate_002_extend_intent_audit;
