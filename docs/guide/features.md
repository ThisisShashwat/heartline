# Features for a classifier

If you are building a classifier for agent-driven sessions, you want one row
of numbers per session. heartline computes 33 of them in SQL (the timing of the gaps, the prompts and
tokens of AI heartbeats, how often the entity changes, the time of day) and writes them to Parquet.
[features.md](../features.md) lists every feature with its exact definition and what to be careful of.

## Export

The export is **redacted by default**: the subject becomes a pseudonym and the session times can be
shifted, so the file is safer to hand to someone. A pseudonym is keyed by a secret salt, which you make
once and which stays beside the database:

```text
$ heartline privacy init
```

Then export a subject's sessions:

```text
$ heartline features export features.parquet --subject demo
```

It writes `features.parquet`, one row per session, and `features.report.json` beside it, which says what
was done to the file. `--raw` writes the table as stored, with the subject name and the absolute times,
and needs no salt: that file must never be shared. `--threshold`, `--tz`, `--scope`, `--since` and
`--until` work as for `heartline sessions`.

The table opens with `subject`, `session_id`, `start_time`, `end_time` and the version of the feature
set, then the features, each in its own type. A feature that has no value for a session (the gap
spread of a session of one heartbeat) is `NULL` and never 0:

```python
import duckdb

duckdb.sql("""
    SELECT session_id, heartbeats, wall_s, credit_ratio_hackatime
    FROM 'features.parquet' ORDER BY session_id LIMIT 3
""").show()
```

## Labels

A model needs labels. A **run** is a stretch of time a known process was working, and
A `runs.jsonl` is the log of such runs: one start line and one end line each (`heartline runs --help`
says what a line holds). `heartline runs load runs.jsonl` saves them in the database, and `heartline features export labelled.parquet --runs` then computes
the features inside each run's window and adds `run_id`, `label` and `wakatime_cli` columns.
`heartline.features.split.split_runs` then divides the runs into a train and a test set by run, stratified
by label, so no run has sessions on both sides ([features.md](../features.md) has the rules and the
leakage guards).

Everything the features are computed from comes from heartbeats and the engines of
[What the engines credit](durations.md). None is computed from `ai_session`, because whether that key
equals the Claude session id could not be checked against real data.

Next: [sharing safely](privacy.md).
