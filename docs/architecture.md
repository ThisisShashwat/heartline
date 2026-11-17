# heartline architecture

Written by worker T001 on 2026-11-18. Later workers follow this file. If you find evidence against a decision, change the decision here, record why in [decisions.md](decisions.md), and say so in the worklog.

Sections: 1 research basis, 2 findings, 3 canonical schema, 4 package layout, 5 storage, 6 libraries, 7 duration engines, 8 test strategy, 9 privacy, 10 transcript bridge and features, 11 unverified items.

## 1. Research basis

All sources were read on 2026-11-18. Pinned versions are what the code below was read at. Re-read the pinned file before vendoring anything from it.

| Source | Pin | Read |
|---|---|---|
| wakatime-cli | tag `v2.28.4` | `pkg/heartbeat/{heartbeat,category,entity}.go`, `pkg/api/heartbeat.go`, `pkg/ai/{ai,claude}.go`, `pkg/offline/offline.go`, `cmd/root.go`, `cmd/offlineprint/offlineprint.go` |
| Hackatime | `main` at `64955ee0023d0b95538f6d305b00cd0cd9188874` (2026-11-17) | `db/schema.rb`, `app/models/heartbeat.rb`, `app/models/concerns/heartbeatable.rb` (blob `d033bd27`), `app/services/heartbeat_ingest.rb`, `heartbeat_import_*.rb`, `wakatime_user_agent_parser.rb`, `app/jobs/heartbeat_export_job.rb`, `config/routes.rb`, `app/controllers/api/hackatime/v1/hackatime_controller.rb`, `app/controllers/api/v1/my/heartbeats_controller.rb` |
| Wakapi | `master` at `5db74df7136c592c6bdaa9be3978bc6ec8d0e41d` (2026-11-15) | `models/{heartbeat,duration,user,shared}.go`, `services/{duration,heartbeat}.go`, `services/imports/*.go`, `models/compat/wakatime/v1/*.go`, `routes/api/heartbeat.go`, `config/config.go` |
| WakaTime docs | live pages | https://wakatime.com/developers (heartbeats, durations, data dumps), https://wakatime.com/faq (keystroke timeout, export) |

URLs, all read through raw GitHub or the GitHub contents API:
- https://github.com/wakatime/wakatime-cli/tree/v2.28.4 (`https://raw.githubusercontent.com/wakatime/wakatime-cli/v2.28.4/<path>`)
- https://github.com/hackclub/hackatime (`https://raw.githubusercontent.com/hackclub/hackatime/main/<path>`)
- https://github.com/muety/wakapi (`https://raw.githubusercontent.com/muety/wakapi/master/<path>`)
- https://wakatime.com/developers and https://wakatime.com/faq
- DuckDB 2.0 storage change: https://duckdb.org/2026/10/21/announcing-duckdb-200 and https://duckdb.org/docs/2.0/operations_manual/migration (taken from search results, pages not opened)

Method caveat. T001 ran in a session where WebFetch was not available, so the files were read through research subagents that return model-processed text. Excerpts quoted here were copied from that output and not byte-compared against git, and no line numbers were available. Anything heartline vendors (the reference SQL above all) must be re-fetched raw by the worker who vendors it, and stored with its commit and blob SHA. Line numbers in [hackatime-tracking.md](hackatime-tracking.md) (`heartbeatable.rb:44-45, 57`) come from an earlier read of `main`. In the pinned blob, cite by method name (`with_capped_duration`, `durations_by_day`, `duration_seconds`).

Library versions were resolved against PyPI with `uv pip compile` and against npm with `npm view` on 2026-11-18: duckdb 2.0.0, polars 2.1.0, pyarrow 26.0.1, pydantic 2.14.3, typer 0.29.1, ijson 3.6.0, orjson 3.13.0, hypothesis 6.170.15, syrupy 7.0.2, pytest 9.2.0, ruff 0.17.5, fastapi 0.163.2, uvicorn 0.54.0, httpx 0.28.1, import-linter 2.16, tzdata 2026.6, mkdocs-material 9.8.1; react 19.3.1, vite 8.3.8, typescript 7.0.2, echarts 6.1.0, vitest 5.1.0, openapi-typescript 7.13.0. Re-check before pinning in `pyproject.toml` or `package.json`.

## 2. Findings that shape the design

**Duration rules differ in kind, not just in the timeout.**
- Hackatime (`heartbeatable.rb`, `with_capped_duration`): every gap between consecutive heartbeats is credited as `LEAST(gap, timeout)` with `timeout = 2.minutes` (120 s). A gap of three hours still credits 120 s. The first heartbeat of a window credits 0. Ordering is `ORDER BY time, heartbeats.id`.
- Wakapi (`services/duration.go`, `getLive`): a gap is credited only when it is below the timeout (`dur < timeout ? dur : heartbeatPadding`, padding is 0). Longer gaps credit nothing and start a new duration. Default timeout is 10 minutes (`DefaultHeartbeatsTimeout`). Durations also split on a change of project, language, editor, OS, machine, category, AI model, branch or file extension, and at local midnight.
- WakaTime (docs and FAQ): heartbeats join into one duration when within the user's keystroke timeout, default 15 minutes. The FAQ example (2 min typing, 13 min break, 1 min typing) gives 3 min at a 10 min timeout and 16 min at 15 and 30 min. That is "credit the gap if within the timeout, else 0", matching Wakapi and not Hackatime. The server code is closed, so this engine can only be checked against documented behaviour.
- Consequence: under Hackatime a heartbeat every 10 minutes earns 2 minutes each. Under a WakaTime 15 minute timeout it earns 10 minutes each, and under Wakapi's default 10 minute timeout (strict `<`) it earns nothing. "Why two tools disagree" is mostly this.
- Wakapi drops heartbeats with type `app` and category `ai coding` from durations (`ExcludeFromDurations`). Hackatime counts them. `leaderboard_eligible` includes both `coding` and `ai coding`, while `coding_only` is `category = 'coding'`.
- Hackatime has several code paths with different boundaries. Ungrouped `duration_seconds` runs `LAG` over the whole scope. Grouped `duration_seconds` partitions by the group expression, so gaps are measured between consecutive heartbeats of the same group and a gap that crosses groups is credited to nobody. `durations_by_day` partitions by user only and buckets each gap by `FLOOR((time - range.begin) / 86400)`, capped at `DURATION_MAX_DAYS = 7`. `daily_durations` buckets by `DATE_TRUNC('day', to_timestamp(time) AT TIME ZONE tz)`.
- The server total is an integer. `duration_seconds` ends in `COALESCE(SUM(duration), 0)::integer` over float seconds.

**Time and identity.**
- wakatime-cli sends `time` as float epoch seconds (microsecond resolution comes from `heartbeatTimestamp` in `pkg/ai/ai.go`). Hackatime stores it in a `float` column. Wakapi rounds to milliseconds.
- Hackatime's export writes `time` as `Time.at(hb.time).iso8601`. Ruby's `iso8601` defaults to zero fractional digits, so exports probably carry whole seconds only. That is inferred from Ruby's default, not seen in a real export. It limits how exactly a total can be reproduced from an export (see section 11).
- Hackatime dedupes on `fields_hash`, an MD5 of the JSON of `user_id branch category dependencies editor entity language machine operating_system project type user_agent line_additions line_deletions lineno lines cursorpos project_root_count time is_write` plus the non-null AI fields. Wakapi dedupes on an xxhash over `UserID Entity Type Category Project Branch Language IsWrite Time`.

**Input formats.**
- Hackatime export: `POST /my/heartbeats/export` (10 minute cooldown) runs `HeartbeatExportJob`, which streams `{"export_info": {...}, "heartbeats": [...]}` into a JSON file, zips it and emails a link. Each row has 26 fields (`id entity type category project language editor operating_system machine branch user_agent is_write line_additions line_deletions lineno lines cursorpos dependencies source_type ai_model ai_session ai_subscription_plan ai_input_tokens ai_output_tokens ai_prompt_length ai_line_changes human_line_changes`) plus `time` (ISO 8601), `created_at`, `updated_at`. It has no `project_root_count` and no `ai_cached_input_tokens`.
- Hackatime import (`HeartbeatImportService`) streams any array keyed `"heartbeats"` from JSON or gzipped JSON (gzip detected by magic bytes `1f 8b`). It forces `source_type = wakapi_import` and ignores `id`, `created_at`, `updated_at`.
- Hackatime API listing: `GET /api/v1/my/heartbeats` renders `{start_time, end_time, total_seconds, heartbeats}`. `total_seconds` is the server's own `heartbeats.duration_seconds` for the window, which makes it a real oracle for engine checks. `heartbeats` is a Rails relation serialised with default column names, so rows include `fields_hash` and `user_id`. Inferred from the controller, not captured.
- WakaTime dump: `POST /users/current/data_dumps` with `{"type": "heartbeats"}`, then a download URL on `wakatime.s3.amazonaws.com`. Layout, taken from Wakapi's parser structs and not from a real file: `{"range": {"start","end"}, "days": [{"date", "heartbeats": [...]}]}`. Rows carry `id`, `time` (float), `machine_name_id`, `user_agent_id`, `created_at` and the usual fields. Editor and OS live behind `user_agent_id`, which both importers resolve with a separate `/users/current/user_agents` call. Neither importer handles zip. Hackatime handles gzip.
- wakatime-cli: heartbeats are one JSON struct (tags in section 3). The offline queue is a bbolt file, `~/.wakatime/offline_heartbeats.bdb`, bucket `heartbeats`, key `Heartbeat.ID()` (`"%f-%s-%s-%s-%s-%s-%s-%t"` over time, cursor position, entity type, category, project, branch, entity, is_write), value the JSON of the struct. It never contains the API key. `wakatime-cli --print-offline-heartbeats N` prints the queue as a JSON array without deleting (default N is 10). I found no maintained Python bbolt reader (PyPI has `boltdb` 0.0.2, a port of the original Bolt, untested against bbolt files). The queue only holds unsent heartbeats, so it is a narrow source anyway.

**AI fields.**
- Declared on `heartbeat.Heartbeat`: `ai_line_changes`, `human_line_changes` (both `*int`, so a 0 is still sent), `ai_prompt_length`, `ai_input_tokens`, `ai_output_tokens`, `ai_cached_input_tokens`, `ai_session`, `ai_subscription_plan`. There is no model field. The model name is folded into `user_agent`, and Hackatime's `WakatimeUserAgentParser` extracts `ai_model` from it, so `ai_model` is derived server-side.
- `human_line_changes` is never set by the Claude parser. It comes from IDE heartbeats through `--human-line-changes`. Claude app heartbeats carry prompt length and tokens only, with `ai_line_changes` nil.
- Hackatime does not store `ai_cached_input_tokens`: it is absent from `HEARTBEAT_KEYS` and from the schema. Any detector trained on Hackatime data cannot use it.
- `category` strings (wakatime-cli): `coding, advising, ai coding, browsing, building, code reviewing, communicating, debugging, designing, indexing, learning, manual testing, meeting, notes, planning, researching, running tests, supporting, translating, writing docs, writing tests`. Entity types: `file, domain, url, event, app`. Hackatime keeps both as plain strings. At ingest it defaults a missing category to `browsing` for `domain` and `url` and `coding` otherwise.

**Operational facts.** The Hackatime bulk endpoint takes at most 100 heartbeats (WakaTime documents 25). Hackatime accepts times in seconds, ms, µs or ns and tries to fix a 1601-epoch offset (`normalize_epoch_time`). Both servers fill editor and OS from the user agent, whose wakatime-cli form is `wakatime/<ver> (<os>-<kernel>-<arch>) <runtime> <editor>/<ver> <plugin>/<ver>`.

<!-- end -->
