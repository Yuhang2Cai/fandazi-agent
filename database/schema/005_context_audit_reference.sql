-- CC-09：仅为独立Agent库追加可空上下文引用，不更新历史记录或业务库。
-- 启用上下文前执行一次；默认关闭部署继续使用旧INSERT，不依赖该列。
ALTER TABLE dianping_intent.intent_decision_audit
    ADD COLUMN context_ref_json JSON NULL COMMENT '固定会话版本、输入来源、解析版本与公开绑定引用';
