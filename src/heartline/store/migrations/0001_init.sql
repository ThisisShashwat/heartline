-- Initial schema (architecture.md section 3). One table holds every source's heartbeats.
-- The columns after dedupe_key mirror heartline.model.heartbeat.Heartbeat, and
-- tests/store/test_schema.py fails if the two drift apart.
-- No foreign keys and no indexes: bulk inserts stay cheap (architecture.md section 5).
-- Timestamps are UTC TIMESTAMP, not TIMESTAMPTZ: DuckDB's Python client needs pytz to return the latter.

CREATE SEQUENCE seq;
CREATE SEQUENCE imports_id;

CREATE TABLE imports (
    id BIGINT PRIMARY KEY DEFAULT nextval('imports_id'),
    subject VARCHAR NOT NULL,
    source_format VARCHAR NOT NULL,
    file_name VARCHAR,
    file_sha256 VARCHAR,
    imported_at TIMESTAMP NOT NULL DEFAULT (current_timestamp AT TIME ZONE 'UTC'),
    rows_read BIGINT NOT NULL DEFAULT 0,
    rows_inserted BIGINT NOT NULL DEFAULT 0,
    rows_duplicate BIGINT NOT NULL DEFAULT 0,
    rows_rejected BIGINT NOT NULL DEFAULT 0,
    meta JSON
);

CREATE TABLE rejects (
    import_id BIGINT NOT NULL,
    row_index BIGINT NOT NULL,
    error VARCHAR NOT NULL,
    raw JSON
);

CREATE TABLE heartbeats (
    seq BIGINT NOT NULL DEFAULT nextval('seq'),
    subject VARCHAR NOT NULL,
    import_id BIGINT NOT NULL,
    dedupe_key VARCHAR NOT NULL,
    source_format VARCHAR NOT NULL,
    source_row_id VARCHAR,
    time DOUBLE NOT NULL,
    created_at DOUBLE,
    origin VARCHAR,
    entity VARCHAR,
    type VARCHAR,
    category VARCHAR,
    project VARCHAR,
    branch VARCHAR,
    language VARCHAR,
    editor VARCHAR,
    operating_system VARCHAR,
    machine VARCHAR,
    user_agent VARCHAR,
    is_write BOOLEAN,
    lineno INTEGER,
    lines INTEGER,
    cursorpos INTEGER,
    line_additions INTEGER,
    line_deletions INTEGER,
    project_root_count INTEGER,
    dependencies VARCHAR[],
    ai_model VARCHAR,
    ai_session VARCHAR,
    ai_subscription_plan VARCHAR,
    ai_input_tokens BIGINT,
    ai_output_tokens BIGINT,
    ai_cached_input_tokens BIGINT,
    ai_prompt_length INTEGER,
    ai_line_changes INTEGER,
    human_line_changes INTEGER
);
