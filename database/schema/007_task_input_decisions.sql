-- AG03 TL-06：归属解释及新run分类持久回执，先于任务切换；仅合成部署，不包含确认凭证。
-- input_key由完整用户/会话/epoch摘要与request_id编码；fingerprint拒绝同ID不同正文/按钮。
CREATE TABLE IF NOT EXISTS agent_task_input_decisions (
    input_key VARCHAR(64) NOT NULL PRIMARY KEY,
    scope_key VARCHAR(64) NOT NULL,
    request_id VARCHAR(100) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    result JSON NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
