-- 会话事件账本迁移：与业务 runs 和交易表隔离，原始事件及工作版本原子推进。

-- IF NOT EXISTS 支持重复部署；摘要租约及展示索引独立保存，不写入任何凭据。

CREATE TABLE IF NOT EXISTS conversation_entities (
	scope_key VARCHAR(64) NOT NULL,
	entity_key VARCHAR(140) NOT NULL,
	version INTEGER NOT NULL,
	fact JSON NOT NULL,
	PRIMARY KEY (scope_key, entity_key)
);

CREATE TABLE IF NOT EXISTS conversation_events (
	scope_key VARCHAR(64) NOT NULL,
	source_id VARCHAR(100) NOT NULL,
	event_seq INTEGER NOT NULL,
	turn_seq INTEGER NOT NULL,
	accepted_version INTEGER NOT NULL,
	fingerprint VARCHAR(64) NOT NULL,
	event JSON NOT NULL,
	PRIMARY KEY (scope_key, source_id, event_seq),
	KEY `ix_context_replay` (`scope_key`, `turn_seq`, `event_seq`)
);

CREATE TABLE IF NOT EXISTS conversation_presentations (
	scope_key VARCHAR(64) NOT NULL,
	presentation_id VARCHAR(100) NOT NULL,
	presentation_version INTEGER NOT NULL,
	fact JSON NOT NULL,
	PRIMARY KEY (scope_key, presentation_id, presentation_version)
);

CREATE TABLE IF NOT EXISTS conversation_scopes (
	scope_key VARCHAR(64) NOT NULL,
	user_id VARCHAR(100) NOT NULL,
	session_id VARCHAR(100) NOT NULL,
	epoch VARCHAR(100) NOT NULL,
	version INTEGER NOT NULL,
	active BOOL NOT NULL,
	updated_at DATETIME NOT NULL,
	PRIMARY KEY (scope_key),
	KEY `ix_context_idle` (`active`, `updated_at`)
);

CREATE TABLE IF NOT EXISTS conversation_snapshots (
	scope_key VARCHAR(64) NOT NULL,
	version INTEGER NOT NULL,
	snapshot JSON NOT NULL,
	PRIMARY KEY (scope_key, version)
);

CREATE TABLE IF NOT EXISTS conversation_summary_jobs (
	job_id VARCHAR(64) NOT NULL,
	scope_key VARCHAR(64) NOT NULL,
	source_hash VARCHAR(64) NOT NULL,
	from_seq INTEGER NOT NULL,
	through_seq INTEGER NOT NULL,
	expected_version INTEGER NOT NULL,
	policy_version VARCHAR(100) NOT NULL,
	status VARCHAR(20) NOT NULL,
	attempts INTEGER NOT NULL,
	lease_owner VARCHAR(100),
	lease_until DATETIME,
	error_code VARCHAR(100),
	PRIMARY KEY (job_id),
	CONSTRAINT ux_context_summary_range UNIQUE (scope_key, from_seq, through_seq, source_hash, policy_version)
);

CREATE TABLE IF NOT EXISTS conversation_summary_segments (
	scope_key VARCHAR(64) NOT NULL,
	job_id VARCHAR(64) NOT NULL,
	segment JSON NOT NULL,
	PRIMARY KEY (scope_key, job_id)
);
