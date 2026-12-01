-- The runs of a runs.jsonl: one row per run of an agent, the ground truth that labels a window of
-- time (backlog T033). `mode` is the label (for example "autonomous" or "prompted"). Times
-- are epoch seconds. A run whose end event is missing has a NULL `ended_at`, `session_id`,
-- `exit_code` and `is_error`. Runs are global to the database, not per subject.

CREATE TABLE runs (
    run_id VARCHAR PRIMARY KEY,
    started_at DOUBLE NOT NULL,
    ended_at DOUBLE,
    task VARCHAR,
    model VARCHAR,
    mode VARCHAR,
    claude VARCHAR,
    wakatime_cli VARCHAR,
    session_id VARCHAR,
    exit_code INTEGER,
    is_error BOOLEAN
);
