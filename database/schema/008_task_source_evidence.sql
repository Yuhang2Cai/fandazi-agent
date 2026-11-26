-- TL-07：受理回执与原文事件同事务固定来源证明，2.2按任务清单验证完整性。
-- 历史行保留NULL，读取时明确拒绝缺证；禁止用当前检查点猜填旧输入证明。
ALTER TABLE dianping_intent.agent_task_turn_receipts
    ADD COLUMN source_evidence JSON NULL COMMENT '可信来源序号、epoch、历史落库状态及原文SHA256';
