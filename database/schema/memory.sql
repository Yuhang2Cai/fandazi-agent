-- Agent长期记忆参考DDL；首次装配由MemoryStore的同名SQLAlchemy表建表。
-- 不操作业务库，不清理历史订单，不包含用户正文或任何凭据。
CREATE TABLE IF NOT EXISTS memory_items (
    id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(128) NOT NULL,
    `key` VARCHAR(32) NOT NULL, value VARCHAR(256) NOT NULL,
    status VARCHAR(32) NOT NULL, source VARCHAR(32) NOT NULL,
    evidence TEXT NOT NULL, confidence VARCHAR(16) NOT NULL,
    updated_at VARCHAR(40) NOT NULL, expires_at VARCHAR(40) NOT NULL,
    version INTEGER NOT NULL, INDEX ix_memory_items_user_id(user_id)
) CHARACTER SET utf8mb4;
-- 观察证据只用于形成待确认建议，使用30天窗口，不作为可注入的长期记录。
CREATE TABLE IF NOT EXISTS memory_observations (
    id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(128), `key` VARCHAR(32),
    value VARCHAR(256), run_id VARCHAR(128), created_at VARCHAR(40),
    INDEX ix_memory_observations_user_id(user_id)
) CHARACTER SET utf8mb4;
-- 与主记录同事务提交，只存ID/版本；补偿读取最新状态，不恢复旧正文。
CREATE TABLE IF NOT EXISTS memory_index_outbox (
    id VARCHAR(36) PRIMARY KEY, memory_id VARCHAR(36) NOT NULL, version INTEGER NOT NULL
) CHARACTER SET utf8mb4;
