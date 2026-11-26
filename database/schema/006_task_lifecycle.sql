-- AG03 Agent独立dianping_intent库：持久执行认领、控制收件箱和检查点索引。
-- Spring权威归属/焦点另库保存；此处只做本地短事务，不以租约到期推断业务未执行。
CREATE TABLE IF NOT EXISTS agent_task_scopes (
  scope_key VARCHAR(64) PRIMARY KEY,
  scope JSON NOT NULL
);
-- 一个task有多个历史run；代次用于隔离晚响应，checkpoint_version属于当前run。
CREATE TABLE IF NOT EXISTS agent_task_registry (
  task_key VARCHAR(64) PRIMARY KEY,
  scope_key VARCHAR(64) NOT NULL,
  task_id VARCHAR(100) NOT NULL,
  task_version INTEGER NOT NULL,
  generation INTEGER NOT NULL,
  blocked_command VARCHAR(100),
  checkpoint_version INTEGER NOT NULL,
  last_run_id VARCHAR(100)
);
-- run归属不可变，不能通过同名goal或模型task字符串合并其他任务。
CREATE TABLE IF NOT EXISTS agent_task_run_bindings (
  run_id VARCHAR(100) PRIMARY KEY,
  task_key VARCHAR(64) NOT NULL
);
-- active_task_key为非空唯一执行占位；过期仅供核查，不能自动给第二个owner。
CREATE TABLE IF NOT EXISTS agent_task_turn_receipts (
  turn_id VARCHAR(100) PRIMARY KEY,
  task_key VARCHAR(64) NOT NULL,
  run_id VARCHAR(100) NOT NULL,
  request_hash VARCHAR(64) NOT NULL,
  fence JSON NOT NULL,
  owner VARCHAR(100) NOT NULL,
  state VARCHAR(30) NOT NULL,
  lease_until DATETIME NOT NULL,
  active_task_key VARCHAR(64) UNIQUE,
  completion JSON,
  submitted BOOLEAN NOT NULL
);
-- 相同commandId仅允许相同请求；abort单向墓碑，ACK与私有检查点/公开pending一起提交。
CREATE TABLE IF NOT EXISTS agent_task_control_inbox (
  command_id VARCHAR(100) PRIMARY KEY,
  scope_key VARCHAR(64) NOT NULL,
  request_hash VARCHAR(64) NOT NULL,
  request JSON NOT NULL,
  decision VARCHAR(10) NOT NULL,
  ack JSON NOT NULL,
  updated_at DATETIME NOT NULL
);
