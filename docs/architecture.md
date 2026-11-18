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
- DuckDB 2.0 storage change: https://duckdb.org/2026/10/21/announcing-duckdb-200 and https://duckdb.org/docs/2.0/operations_manual/migration (the announcement is from search results, T004 read the migration page)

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
- wakatime-cli sends `time` as float epoch seconds. For AI sync, `heartbeatTimestamp` in `pkg/ai/ai.go` folds the transcript timestamp's nanoseconds into the float, so resolution is limited by float64 (about 0.2 µs at current epoch values). Hackatime stores it in a `float` column. Wakapi rounds to milliseconds.
- Hackatime's export writes `time` as `Time.at(hb.time).iso8601`. Ruby's `iso8601` defaults to zero fractional digits, so exports probably carry whole seconds only. That is inferred from Ruby's default, not seen in a real export. It limits how exactly a total can be reproduced from an export (see section 11).
- Hackatime dedupes on `fields_hash`, an MD5 of the JSON of `user_id branch category dependencies editor entity language machine operating_system project type user_agent line_additions line_deletions lineno lines cursorpos project_root_count time is_write` plus the non-null AI fields. Wakapi dedupes on an xxhash over `UserID Entity Type Category Project Branch Language IsWrite Time`.

**Input formats.**
- Hackatime export: `POST /my/heartbeats/export` (10 minute cooldown) runs `HeartbeatExportJob`, which streams `{"export_info": {...}, "heartbeats": [...]}` into a JSON file, zips it and emails a link. Each row has 27 fields (`id entity type category project language editor operating_system machine branch user_agent is_write line_additions line_deletions lineno lines cursorpos dependencies source_type ai_model ai_session ai_subscription_plan ai_input_tokens ai_output_tokens ai_prompt_length ai_line_changes human_line_changes`) plus `time` (ISO 8601), `created_at`, `updated_at`. It has no `project_root_count` and no `ai_cached_input_tokens`.
- Hackatime import (`HeartbeatImportService`) streams any array keyed `"heartbeats"` from JSON or gzipped JSON (gzip detected by magic bytes `1f 8b`). It forces `source_type = wakapi_import` and ignores `id`, `created_at`, `updated_at`.
- Hackatime API listing: `GET /api/v1/my/heartbeats` renders `{start_time, end_time, total_seconds, heartbeats}`. `total_seconds` is the server's own `heartbeats.duration_seconds` for the window, which makes it a real oracle for engine checks. `heartbeats` is a Rails relation serialised with default column names, so rows include every column of the table: `fields_hash` and `user_id`, and also `deleted_at`, `ip_address`, `ja4_id` and `ysws_program` (T011 read `db/schema.rb`). Inferred from the controller and the schema, not captured.
- WakaTime dump: `POST /users/current/data_dumps` with `{"type": "heartbeats"}`, then a download URL on `wakatime.s3.amazonaws.com`. Layout, taken from Wakapi's parser structs and not from a real file: `{"range": {"start","end"}, "days": [{"date", "heartbeats": [...]}]}`. Rows carry `id`, `time` (float), `machine_name_id`, `user_agent_id`, `created_at` and the usual fields. Editor and OS live behind `user_agent_id`, which both importers resolve with a separate `/users/current/user_agents` call. Neither importer handles zip. Hackatime handles gzip.
- wakatime-cli: heartbeats are one JSON struct (its tags are listed in formats.md). The offline queue is a bbolt file, `~/.wakatime/offline_heartbeats.bdb`, bucket `heartbeats`, key `Heartbeat.ID()` (`"%f-%s-%s-%s-%s-%s-%s-%t"` over time, cursor position, entity type, category, project, branch, entity, is_write), value the JSON of the struct. It never contains the API key. `wakatime-cli --print-offline-heartbeats N` prints the queue as a JSON array without deleting (default N is 10). I found no maintained Python bbolt reader (PyPI has `boltdb` 0.0.2, a port of the original Bolt, untested against bbolt files). The queue only holds unsent heartbeats, so it is a narrow source anyway.

**AI fields.**
- Declared on `heartbeat.Heartbeat`: `ai_line_changes`, `human_line_changes` (both `*int`, so a 0 is still sent), `ai_prompt_length`, `ai_input_tokens`, `ai_output_tokens`, `ai_cached_input_tokens`, `ai_session`, `ai_subscription_plan`. There is no model field. The model name is folded into `user_agent`, and Hackatime's `WakatimeUserAgentParser` extracts `ai_model` from it, so `ai_model` is derived server-side.
- `human_line_changes` is never set by the Claude parser. It comes from IDE heartbeats through `--human-line-changes`. Claude app heartbeats carry prompt length and tokens only, with `ai_line_changes` nil.
- Hackatime does not store `ai_cached_input_tokens`: it is absent from `HEARTBEAT_KEYS` and from the schema. Any detector trained on Hackatime data cannot use it.
- `category` strings (wakatime-cli): `coding, advising, ai coding, browsing, building, code reviewing, communicating, debugging, designing, indexing, learning, manual testing, meeting, notes, planning, researching, running tests, supporting, translating, writing docs, writing tests`. Entity types: `file, domain, url, event, app`. Hackatime keeps both as plain strings. At ingest it defaults a missing category to `browsing` for `domain` and `url` and `coding` otherwise.

**Operational facts.** The Hackatime bulk endpoint takes at most 100 heartbeats (WakaTime documents 25). Hackatime accepts times in seconds, ms, µs or ns and tries to fix a 1601-epoch offset (`normalize_epoch_time`). Both servers fill editor and OS from the user agent, whose wakatime-cli form is `wakatime/<ver> (<os>-<kernel>-<arch>) <runtime> <editor>/<ver> <plugin>/<ver>`.

## 3. Canonical heartbeat schema

One DuckDB table, `heartbeats`, holds every source. The DDL lives in `store/migrations/0001_init.sql`. The pydantic model `heartline.model.heartbeat.Heartbeat` mirrors every column a source can carry, and a test compares the model's fields and types with `information_schema.columns` so the two cannot drift. No code generation. The store sets four columns itself, so they are not model fields: `seq`, `subject` and `import_id` come from the import (`insert_batch` takes `subject` as an argument, so a parser never needs to know it) and `dedupe_key` is computed in SQL. Timestamps in the bookkeeping tables (`imports.imported_at`, `schema_version.applied_at`) are UTC `TIMESTAMP`, not `TIMESTAMPTZ`, because DuckDB's Python client needs `pytz` to return a `TIMESTAMPTZ` and `pytz` is not a dependency. A test fails if a `TIMESTAMPTZ` column appears.

| Column | DuckDB type | Meaning |
|---|---|---|
| `seq` | BIGINT NOT NULL | Insert order from a sequence. The stand-in for Hackatime's `heartbeats.id` in `ORDER BY time, id`. |
| `subject` | VARCHAR NOT NULL | Whose heartbeats these are, a local label (`me`, `run-0042`). Default `default`. Never a Slack id or API user id. |
| `import_id` | BIGINT NOT NULL | Row in `imports`. |
| `source_format` | VARCHAR NOT NULL | `hackatime-export`, `hackatime-api`, `wakatime-dump`, `wakatime-cli-json`, later `claude-predicted` and `synthetic`. |
| `source_row_id` | VARCHAR | The source's own id when it has one (`id` in exports and dumps). |
| `dedupe_key` | VARCHAR NOT NULL | MD5 hex over the content fields, see below. |
| `time` | DOUBLE NOT NULL | Epoch seconds, UTC. Must stay DOUBLE (section 7). |
| `created_at` | DOUBLE | Server receive time, epoch seconds. `created_at - time` exposes backdated heartbeats, which the AI sync produces. |
| `origin` | VARCHAR | Hackatime `source_type` (`direct_entry`, `wakapi_import`, `test_entry`) or Wakapi `Origin`. |
| `entity`, `type`, `category` | VARCHAR | As sent. `type` is `file`, `app`, `domain`, `url` or `event`. |
| `project`, `branch`, `language` | VARCHAR | As sent. |
| `editor`, `operating_system`, `machine`, `user_agent` | VARCHAR | As stored by the source. |
| `is_write` | BOOLEAN | |
| `lineno`, `lines`, `cursorpos`, `line_additions`, `line_deletions`, `project_root_count` | INTEGER | |
| `dependencies` | VARCHAR[] | |
| `ai_model`, `ai_session`, `ai_subscription_plan` | VARCHAR | `ai_model` is derived from the user agent by the server, not sent by wakatime-cli. |
| `ai_input_tokens`, `ai_output_tokens`, `ai_cached_input_tokens` | BIGINT | |
| `ai_prompt_length`, `ai_line_changes`, `human_line_changes` | INTEGER | `ai_line_changes` can be negative (it is `NewLines - OldLines`). |

Supporting tables: `imports` (id, subject, source_format, file name, file SHA-256, imported_at, rows read, inserted, duplicate, rejected, `meta` JSON that carries things like the API listing's `total_seconds`), `rejects` (import_id, row index, error, raw row as JSON), `schema_version`. Milestone 4 adds `runs`.

Value rules, applied by the model for every source:
1. **No invented values.** A column is NULL when the source did not carry it. Parsers do not default `category` to `coding` the way Hackatime ingest does. The only derivations allowed are explicit ones: editor, OS and `ai_model` from a user agent (a port of `WakatimeUserAgentParser`), and editor and OS from a user-agent lookup file the user supplies for WakaTime dumps.
2. **Time.** Accept a number or an ISO 8601 string. Numbers are normalised the way Hackatime's `normalize_epoch_time` does it: seconds when in `[1e9, 2e9)`, else try dividing by 1e3, 1e6, 1e9, then try subtracting the 1601 offset `11644473600`. Anything else is rejected with a reason, not clamped. Re-read raw at the pinned commit by T003: the band is `[1_000_000_000, 2_000_000_000)` (Hackatime's `EPOCH_SANE_MIN` and `EPOCH_SANE_MAX`), so times before 2001-09-09 or from 2033-05-18 on are rejected, as the server does. A numeric string counts as a number. An ISO 8601 string must carry a UTC offset (Hackatime's `Time.parse` assumes the server's local zone, which would make an import depend on the machine), and the parsed time goes through the same band check. Booleans are rejected. `created_at` follows the same rule, and a `created_at` that fails it rejects the row.
3. **Strings.** Strip NUL bytes. Empty string becomes NULL.
4. **Rejected rows** go to `rejects` with the raw JSON. They never abort an import. The import summary prints the reject count.
5. **Dedupe key.** `md5` over the unit-separator-joined text of `subject`, `time`, `entity`, `type`, `category`, `project`, `branch`, `language`, `editor`, `operating_system`, `machine`, `user_agent`, `is_write`, `lineno`, `lines`, `cursorpos`, `line_additions`, `line_deletions`, `project_root_count`, `dependencies` and the nine `ai_*` fields, with NULL as `\x00`. This mirrors Hackatime's `fields_hash` closely enough that heartline counts and the server counts agree. It is implemented once, as the persisted macro `dedupe_key(parts)` in migration `0002_dedupe_key.sql`, and unit tested. The fields that go into it are `KEY_COLUMNS` in `store/insert.py`, and a test compares that tuple with this list. Empty string and NULL are the same marker, and so are an empty `dependencies` list and NULL. Source columns outside the key (`source_format`, `source_row_id`, `created_at`, `origin`) never make a new heartbeat. Known limit: a value that itself contains the unit separator could collide with a different row, which real data does not do. Within one batch, a repeated key keeps its first row. Re-importing the same file inserts nothing.
6. **Cross-format overlap.** The same heartbeats arriving through two formats get different keys, because the export has second resolution. `heartline import` warns when a new import overlaps, in time, existing rows of the same subject from a different `source_format`, and refuses unless `--allow-overlap` is given. Implemented in `ingest/runner.py` (T012): the file's range is the earliest and latest readable `time` among its rows, a stored row of the same subject and another format with a `time` inside it counts, and `OverlapError` is raised before anything is stored (`allow_overlap` records the overlap in `imports.meta` and in the summary's warnings). The file is only scanned for its range when the subject has rows of another format at all. Two fixtures whose rows share every key field and a whole-second time dedupe across formats, which is correct and is also why the check is a warning and not a guarantee.

### Source mapping

`=` means a direct copy of the same-named field. `?` means the cell comes from a reading of code and no real file was seen.

| Canonical | `hackatime-export` | `hackatime-api` | `wakatime-dump` | `wakatime-cli-json` |
|---|---|---|---|---|
| `time` | `time`, ISO 8601, probably whole seconds (`?`) | `time`, float (`?`) | `time`, float | `time`, float |
| `created_at` | `created_at`, ISO 8601 | `created_at` (`?`) | `created_at`, ISO 8601 | absent |
| `origin` | `source_type` | `source_type` (`?`) | absent | absent |
| `source_row_id` | `id` | `id` | `id` | absent (the offline key `ID()` is not in the value) |
| `entity`, `type`, `category`, `project`, `branch`, `language`, `is_write`, `lineno`, `lines`, `cursorpos` | = | = | = | = (`omitempty`, so absent means NULL) |
| `line_additions`, `line_deletions` | = | = | = (`?`) | absent |
| `project_root_count` | absent | = (`?`) | `?` | = |
| `dependencies` | = | = | a comma-separated string in WakaTime's heartbeat docs, split on commas (a list is kept) (`?`) | = |
| `editor`, `operating_system` | = | = | lookup via `user_agent_id` when the user supplies a user-agents file, else NULL | parsed from `user_agent` |
| `machine` | = | = | `machine_name_id`, an opaque id, kept as is | absent (the struct has no machine field, Hackatime reads an `X-Machine-Name` header instead) |
| `user_agent` | = | = | lookup via `user_agent_id`, else NULL | = |
| `ai_model` | = | = | `ai_model` when present | parsed from `user_agent` |
| `ai_session`, `ai_subscription_plan`, `ai_input_tokens`, `ai_output_tokens`, `ai_prompt_length`, `ai_line_changes`, `human_line_changes` | = | = | = | = |
| `ai_cached_input_tokens` | absent | absent (no column) | = | = |

Readers, all streaming through `ijson` so a multi-gigabyte dump never sits in memory:

| Format | Container | ijson prefix | How it is recognised |
|---|---|---|---|
| `hackatime-export` | zip with one `.json` member, or plain JSON | `heartbeats.item` | top-level key `export_info` |
| `hackatime-api` | plain JSON | `heartbeats.item` | top-level keys `total_seconds` and `heartbeats` |
| `wakatime-dump` | plain or gzip JSON | `days.item.heartbeats.item` | top-level key `days` |
| `wakatime-cli-json` | plain JSON array (`--print-offline-heartbeats`, the `--extra-heartbeats` stdin shape, a bulk request body) | `item` | top-level array |

Container is detected by magic bytes (`PK\x03\x04` zip, `1f 8b` gzip), not by file extension. `--format` overrides detection. The wakatime-cli offline queue as a raw `.bdb` file is parked: see section 11.

## 4. Package layout

`uv init --package` src layout. The distribution and the import package are both `heartline`. The CLI entry point is `heartline = "heartline.cli:app"`.

```
src/heartline/
  __init__.py        __version__, read from package metadata (pyproject.toml is the single source)
  cli.py             Typer root app: global options, registers command groups, no logic
  commands/          thin Typer modules, one per group: db, importing, inspect, durations,
                     sessions, transcripts, features, flags, runs, serve (T046), privacy, synth;
                     options.py holds the shared option types (--db)
  model/             heartbeat.py (pydantic Heartbeat, normalize_time), vocab.py (categories, types)
  store/             connect.py, migrate.py, info.py, migrations/NNNN_*.sql, insert.py,
                     imports.py, sql/*.sql (queries too long to inline), queries.py
  ingest/            container.py (zip/gzip/plain), stream.py (ijson), detect.py, useragent.py,
                     formats/{hackatime_export,hackatime_api,wakatime_dump,wakatime_cli}.py,
                     runner.py (file -> parsed batches -> store)
  durations/         base.py (EngineParams, DurationEngine), registry.py, hackatime.py,
                     wakatime.py, wakapi.py, scopes.py (named predicates), scoped.py (narrow by
                     scope and window), render.py (fill the SQL templates), sql/*.sql (the ports),
                     reference/*.sql (vendored), report.py (totals for the CLI), compare.py
  sessions/          sessionize.py, metrics.py, breakdown.py, days.py, gaps.py
  transcripts/       claude.py (JSONL reader), predict.py, runs.py (runs.jsonl), verify.py
  features/          registry.py, groups/*.py, assemble.py, export.py (Parquet)
  flags/             registry.py, rules/*.py (SQL templates), evaluate.py, thresholds.py
                     (heartline.toml), report.py (Markdown and JSON)
  privacy/           pseudonymize.py, export.py, scan.py
  synth/             generator.py, profiles.py (writes files in the real source formats)
  web/               app.py (FastAPI), routes/*.py, static/ (built frontend, not committed)
web/                 frontend source (Vite, React, TypeScript), repo root, outside the Python package
tests/               mirrors src/heartline; tests/fixtures/<format>/; tests/golden/
docs/
```

**Layering.** Dependencies point down this list and never up or sideways, so every file reads top to bottom and there are no cycles:

```
cli > commands > web > { transcripts | features | flags | privacy | synth } > sessions > durations > ingest > store > model
```

The five packages in braces are siblings and do not import each other. `privacy` and `synth` may import only `model` and `store` (privacy is the security-critical path, so its import surface stays small and auditable). The contract is enforced, not hoped for: `import-linter` runs a `layers` contract plus a `forbidden` contract for `privacy` and `synth`, configured in `pyproject.toml`, and runs as a pytest test. T002 sets it up on the packages that exist, and every item that adds a package adds it to the contract in the same commit, so each later item is checked from the start.

**Conventions.**
- A command module parses options, calls one function in a lower layer, and renders the result (Rich table, or JSON with `--json`). No SQL and no business logic in `commands/`.
- DuckDB connections are passed as arguments (`con`). No module-level connections or globals.
- SQL longer than about five lines lives in a `.sql` file next to the code that uses it, loaded with `importlib.resources`, with a header comment that says what it is and where it came from.
- Functions are small and single purpose. Files are short and read top to bottom.
- Global CLI options: `--db PATH` (env `HEARTLINE_DB`, default `./heartline.duckdb`), `--subject NAME`, `--tz ZONE` (default `UTC`), `--json`. They are declared on the root in `cli.py` and handed to every command that has the same option as a default (`commands/globals.py`); the option after the command name wins over the root, the root over `HEARTLINE_DB` (T045, docs/cli.md).
- Errors: a `ValueError` or `OSError` from anywhere below the root, and a database file that cannot be opened, is `error: ...` on stderr with exit status 1 (`commands/group.py`, `commands/opening.py`); anything else is a bug and keeps its traceback. A command line Click cannot read exits with 2. Every `Typer` is built by `make_app` (`commands/group.py`) so that the help is Markdown and wraps to the terminal.

**Data flow.** Source file (zip, gzip or JSON) -> `ingest` streams and validates rows -> `store` dedupes and inserts into DuckDB -> engines, sessions, features and flags read relations through SQL -> output as Rich tables, JSON, Parquet or HTTP for the dashboard.

## 5. Storage

**Decision: one embedded DuckDB file (`duckdb>=2,<3`), with Parquet at the boundaries (feature export, redacted export).**

Why DuckDB:
1. The reference duration logic is Postgres SQL built on `LAG(...) OVER (PARTITION BY ... ORDER BY time, id)`, `LEAST`, `COALESCE`, `FILTER (WHERE ...)` and `AT TIME ZONE`. On duckdb 2.0.0 (Windows, this machine) a probe with exactly those constructs ran unchanged, including `AT TIME ZONE 'Asia/Kolkata'` through the bundled ICU. So the vendored Hackatime SQL needs only trivial edits, and the diff against upstream stays reviewable. That is what makes the engines verifiable (section 7).
2. Columnar and vectorised, so window functions over millions of heartbeats are cheap. The assumption is "up to low millions of rows per subject". T006 benchmarks 5 million synthetic rows before anyone relies on it.
3. Reads and writes Parquet natively. Feature export and redacted export need no extra library.
4. Embedded and single file: no server, which fits "works on exports and local files" (project.md non-goals).
5. Returns Arrow and Polars frames without copying when a task needs a dataframe.

Rejected:
- **SQLite.** Row store, so wide scans over millions of rows are slower. It has window functions but no `LEAST` (scalar `MIN(a, b)` instead), no `AT TIME ZONE` or `DATE_TRUNC`, no list columns and no Parquet. The reference SQL would have to be rewritten, which widens the exact gap the tests exist to close. Its stable file format is a real advantage but not decisive.
- **Plain Parquet plus Polars.** No transactional append, no dedupe on re-import, no `imports` bookkeeping, and every import adds files or rewrites one. The reference SQL would be re-expressed as Polars expressions, again widening the gap. Parquet stays as the interchange format.
- **Postgres.** Most faithful to the reference, but it needs a server, which breaks local-first. It is used as an optional oracle instead: CI can run the vendored SQL verbatim on a real Postgres (section 8).
- **pandas, in memory only.** Memory bound for large dumps, no persistence.

Risks and how they are handled:
- **DuckDB 2.0 storage format.** DuckDB before 2.0 cannot open a file written in the 2.0 format. So the `.duckdb` file is a rebuildable cache. The user keeps the source exports, `imports` records each file's SHA-256, and rebuilding means running `heartline import` again. `heartline db info` prints the DuckDB version and the storage version label. Parquet export is the durable form. What T004 found (migration guide https://duckdb.org/docs/2.0/operations_manual/migration read through WebFetch, so short quotes and a model summary, plus probes on duckdb 2.0.0 on Windows):
  - The guide says: "DuckDB versions before 2.0.0 *cannot read* database files that use the DuckDB 2.0.0 storage format." It also says 2.0.0 reads and writes files from earlier versions, that those files "keep their storage version when v2.0.0 writes to them" (so there is no automatic upgrade), and that moving a 1.x database means `EXPORT DATABASE` with the old binary and `IMPORT DATABASE` with the new one. Opening a newer file with v1.5.6 fails with "Trying to read a database file with version number 69, but we can only read versions between 64 and 68."
  - `storage_compatibility_version` is a DuckDB configuration option. It is set with `duckdb.connect(path, config={"storage_compatibility_version": "v1.5.0"})` or `ATTACH ... (STORAGE_VERSION 'v1.5.0')`. The default is `latest`. `duckdb_settings()` describes it as "Sets the DuckDB version for which data is serialized to the DuckDB file during checkpointing. Can differ from the version of the DuckDB instance." The accepted values are the release names from `v0.0.4` through `v2.0.0` plus `latest`, and any other string raises `InvalidInputException` listing them.
  - It decides the format version written into the file. Version numbers read from bytes 12 to 19 of the file (little-endian, after the 8 byte checksum and the `DUCK` magic): `v1.0.0` gives 64, `v1.4.0` gives 67, `v1.5.0` and `v1.5.6` give 68, `v2.0.0` and `latest` give 999. The guide says 69 for 2.0 files, and this build wrote 999. That is unresolved (the guide may describe a different build, or 999 may be how `latest` is marked). Offsets 64 to 68 agree with the guide's error message, so the reading of the header is right for the older versions.
  - `duckdb_databases()` has a `tags` map with a `storage_version` label for a file database: `v1.0.0+`, `v1.4.0+`, `v1.5.0+` (for both 1.5.x) and `v2.0.0+` for the files above. `heartline db info` prints that label, because it is a SQL surface and the raw header number is not stable. A file created with `latest` and reopened with the default settings stays `v2.0.0+` after a write.
  - Decision: heartline does not set the option, so files use `latest`. On this build `v2.0.0` and `latest` write the same header, so pinning gains nothing today, and the file is a rebuildable cache. Revisit if a later 2.x starts writing a newer format and users need one file to open on two 2.x versions.
- **Batch loading.** `insert_batch` serialises each row with `model_dump_json()`, binds the list as one parameter and stages it with `json_transform_strict` (the lenient `json_transform` turns a value of the wrong type into NULL without saying so). Measured on this machine for 50,000 rows with 34 columns, T005: `executemany` about 200 rows/s (2,000 rows took 9.8 s), column-wise list parameters about 19,000 rows/s, JSON about 69,000 rows/s including the serialisation. JSON needs no extra dependency, where Arrow, pandas or Polars would. Each call also costs about 50 ms of fixed planning however small the batch, so callers send batches of tens of thousands of rows (T012 uses 50,000).
- **Validation speed (T006, T006a).** T006 measured `Heartbeat.model_validate` at 24,355 rows/s on a Hackatime export row and 53,963 rows/s on a wakatime-cli row (1 million calls each). T006a replaced the validator per field with one model-level `clean_row` and gave `normalize_time` fast paths: 40,104 and 94,737 rows/s (1 million calls each, same machine, 1.65 and 1.76 times faster), so a 1 million row export spends about 25 s validating instead of about 41 s. An export row is still under the 100,000 target and will stay there with pydantic. A row of 32 keys costs about 22 to 25 µs: pydantic alone takes about 7.5 to 11 µs to validate the 32 fields (bare pydantic on a clean row), and `clean_row` takes about 10 to 12 µs, of which about 4 µs is the two ISO time normalisations (2.05 µs each, see the paragraph after the tables) and the rest is the pass over 32 keys. Neither part has one cheap fix left: the cost is per field. Decision: stay on pydantic, no msgspec. Behind the same cleaning, msgspec reached 39,000 to 74,000 rows/s on an export row against 38,000 to 46,000 for pydantic over three runs (1.5 to 1.6 times in the two quiet runs, 0.9 in the noisy one): under the 2 times bar, and still under 100,000. On a wakatime-cli row it reached 183,000 to 266,000 against 74,000 to 97,000 (2.4 to 2.8 times), but that row already runs at about 95,000 rows/s with pydantic, and the item's bar is set on the export row. A second field list, no JSON Schema for the schema-sync test and a shim for `source_row_id` (msgspec does not turn an int into text) are not worth that. Revisit only if T012's end-to-end import benchmark shows validation dominating once the parsers exist.
- **Single writer.** One process writes at a time. The web server opens the database `read_only=True`. Several read-only processes are fine while no writer is active.
- **No unique index on `dedupe_key`.** DuckDB's ART indexes add memory and slow bulk loads. Instead, each import stages its batch in a temp table and runs `INSERT ... SELECT ... WHERE NOT EXISTS` against `(subject, dedupe_key)`, inside one transaction, ordered by `(time, seq)` so zone maps stay tight. T006 measured it against a primary key on `(subject, dedupe_key)` at 5 million rows (first table below) and the index lost: new rows insert 3.9 times slower, the bulk build takes 2.5 times longer and the file is 4.9 times larger, in return for a duplicate path that is only about 0.4 s faster per 50,000 rows. The design stands. Its cost is that each batch scans the subject's stored keys. T006b restricts the stored side to `time BETWEEN <batch minimum> AND <batch maximum>` (equal keys have equal `time`, because `time` is in the key), so zone maps skip the row groups outside the batch's range. The bounds are read from the staged batch and passed as parameters. Measured below: the insert statement gets about a third faster for a batch in a narrow range or after all stored rows, and about 10 percent faster for a batch covering most of the stored range, where nothing can be skipped.
- **Default location.** `./heartline.duckdb`, gitignored, overridable with `--db` or `HEARTLINE_DB`. No `platformdirs` dependency.

Measured in T006 on this machine (Windows, duckdb 2.0.0). The machine is noisy: the same validation figure varied by up to 40 percent between runs, so read smaller differences as noise. The insert numbers are one run each. Insert benchmark, `tests/benchmarks/test_store.py`: 5,000,000 stored rows built in 500,000-row chunks, then 50,000-row batches through `insert_batch`, which includes staging them (about 0.7 s of each figure).

| | no index (the design) | primary key on `(subject, dedupe_key)` |
|---|---|---|
| bulk build of 5,000,000 rows | 51.5 s | 130.0 s |
| database file after `CHECKPOINT` | 158 MB | 775 MB |
| 50,000 new rows | 2.64 s | 10.21 s |
| 50,000 duplicate rows | 2.16 s | 1.76 s |
| 50,000 rows, half duplicates | 3.00 s | 2.58 s |

At 500,000 stored rows the same test gave 2.0 s against 4.4 s to build, 17 MB against 50 MB, and 1.05 s against 5.94 s for 50,000 new rows. Building the 5 million rows as one `INSERT ... ORDER BY time` printed nothing in over 12 minutes and I stopped it, so the build now sorts nothing (the rows are generated in time order) and runs in 500,000-row chunks. I changed both at once and did not isolate which one mattered.

T006b, the time range on the anti-join, 5,000,000 stored rows, no index (`tests/benchmarks/test_prune.py`). It times the insert statement alone on one staged batch of 50,000 rows, with and without `AND stored.time BETWEEN $time_low AND $time_high`, 7 runs each, interleaved and rolled back, because end-to-end `insert_batch` timings moved more between runs than the saving. Seconds, minimum then median:

| batch | without the range | with the range |
|---|---|---|
| 50,000 new rows, after every stored row | 0.744 / 0.922 | 0.528 / 0.743 |
| 50,000 duplicates, narrow range | 0.467 / 0.697 | 0.327 / 0.423 |
| 25,000 new, 25,000 duplicates, range covering about 68 percent of stored times | 0.596 / 0.657 | 0.490 / 0.595 |

An earlier scratch run of the same comparison agreed (0.83 / 0.56 s new, 0.60 / 0.39 s duplicates, 0.67 / 0.62 s wide) and also tried the bounds as literals (the same as parameters) and as scalar subqueries over the staged rows (the same on narrow batches, slower on the wide one, 0.88 s, so parameters it is). A batch that covers the whole stored range gets no pruning and pays only the `min`/`max` query over the staged table, which is a few milliseconds. End to end, `tests/benchmarks/test_store.py -k anti-join` gave, for 50,000 new, duplicate and half-duplicate rows: 1.44 / 1.01 / 0.96 s before the range and 1.31 / 0.87 / 1.79 s and 1.53 / 1.13 / 1.38 s in two runs after it. The machine was slower in the second run (the 5 million row build took 30.5 s, 37.8 s, then 44.5 s), and the half-duplicate figure in the first run is noise, since the isolated comparison shows that case 8 to 18 percent faster. So the end-to-end numbers cannot show the saving: the statement is only about half of a batch's time, the rest being `model_dump_json` and staging (about 0.7 s). T006's figure of about 2 s per batch for the scan came from a noisy run: today the whole statement without the range takes 0.5 to 0.9 s, and a 1 million row import into a database that holds 5 million takes roughly 20 batches of about 1.3 s, not 50 s.

Validation benchmark, `tests/benchmarks/test_validation.py` for the first line and `test_validation_alternatives.py` for the rest, rows per second, Hackatime export row (32 keys, ISO times) then wakatime-cli row (12 keys, float time). The alternatives file was run three times, shown in order: a scratch copy of it, the committed test, and the committed test again after a restructure:

| | export row | wakatime-cli row |
|---|---|---|
| `Heartbeat.model_validate`, 1,000,000 calls | 24,355 | 53,963 |
| same, 200,000 calls | 24,800 / 24,100 / 17,200 | 63,500 / 67,400 / 39,300 |
| pydantic with one model-level cleaner | 38,500 / 30,500 / 37,900 | 89,000 / 84,700 / 59,000 |
| bare pydantic on an already clean row | 107,700 / 115,700 / 118,000 | 165,800 / 170,100 / 228,100 |
| the cleaning alone | 54,100 / 63,100 / 53,200 | 216,300 / 178,500 / 250,700 |
| msgspec after the same cleaning | 49,100 / 50,500 / 30,900 | 112,800 / 146,800 / 146,000 |
| msgspec on an already clean row | 461,400 / 598,900 / 769,500 | 689,700 / 1,106,600 / 880,100 |

After T006a (`clean_row` is the model's own cleaner, so the alternatives file now measures the real one; the pydantic-with-a-model-level-cleaner line of the table above is therefore `Heartbeat` itself). The same three kinds of run, in order. The first run of `clean_row` alone on an export row (23,031) is an outlier from a busy machine: the msgspec core in that same run was also far below its other readings:

| | export row | wakatime-cli row |
|---|---|---|
| `Heartbeat.model_validate`, 1,000,000 calls | 40,104 | 94,737 |
| same, 200,000 calls, three runs | 44,078 / 37,739 / 46,459 | 74,202 / 75,435 / 96,912 |
| `clean_row` alone | 23,031 / 98,619 / 82,443 | 396,831 / 308,256 / 348,045 |
| bare pydantic on an already clean row | 87,314 / 118,753 / 134,230 | 158,534 / 158,371 / 209,390 |
| msgspec after `clean_row` (with the `source_row_id` shim) | 39,077 / 59,914 / 73,874 | 265,673 / 185,401 / 183,051 |
| msgspec on an already clean row | 219,076 / 179,946 / 782,499 | 1,133,390 / 877,559 / 854,984 |

T012, an import end to end (`tests/benchmarks/test_import.py`, 1,000,000 synthetic wakatime-cli rows of 10 keys, a 287 MB plain file, into a file database): the first import took 57.4 s (17,408 rows/s) and importing the same file again, every row a duplicate, took 45.5 s (21,979 rows/s). Where the time goes, measured on 200,000 of those rows (a scratch script, one run): ijson parsing 1.17 s (171,000 rows/s), parsing plus validation 4.07 s (49,000 rows/s, so validation about 2.9 s or 69,000 rows/s), and `insert_batch` 5.58 s for new rows (35,900 rows/s) and 4.85 s for duplicates, of which `model_dump_json` is 1.05 s (190,000 rows/s). So `insert_batch` is about 58 percent of an import, validation 30 percent and parsing 12 percent. The insert side is staging plus the SQL statement (a 28-column `md5` key, a window to keep the first of a repeated key, the anti-join, an `ORDER BY`, a 34-column insert). Nothing here is a blocker: a 1 million row export takes about a minute. If import speed ever matters, that statement is where to look first.

T008 then moved the two time normalisations out of `clean_row` into field validators on `time` and `created_at`. With them inside the model-level cleaner, a bad time raised before pydantic looked at the other fields, so a reject listed only the time problem where the T003 validators listed every bad field. Measured interleaved in one process (best of 14 runs of 100,000 calls): 47,400 against 49,100 rows/s on an export row and 112,200 against 119,900 on a wakatime-cli row, so 3 to 7 percent slower for complete reject reasons. The 1,000,000-call benchmark re-run after the move read 35,621 and 86,287 rows/s, which is inside this machine's run-to-run noise. The numbers in the tables above are from the layout before this move.

`normalize_time` before and after T006a: an ISO string 212,000 then 402,000 calls/s, a float 321,000 then 3.7 million. One ISO string now costs 2.05 µs, made of the numeric-text regex that fails on it (0.63 µs), `datetime.fromisoformat` (0.52), `.timestamp()` (0.39), the `int | float | str` type check (0.39) and calls. The type check and the regex could be reordered for about 0.3 µs a call, less than the noise between runs, so they were left alone. Dropping the null keys before validating was tried and did not help: pydantic validated the 20 non-null keys and all 32 keys at the same speed (134,000 against 133,000 rows/s). msgspec is not a dependency: run the comparison with `uv run --with msgspec`.

## 6. Libraries

Versions are the ones resolved on 2026-11-18. A library is added to `pyproject.toml` by the first item that needs it, not before. Today only `typer`, `pytest` and `ruff` are installed.

| Need | Choice | Why | Rejected |
|---|---|---|---|
| CLI | Typer 0.29.1 (Rich output included) | Type-hint driven, about 20 subcommands without boilerplate. Built on Click. | argparse (verbose at this size), plain Click (more boilerplate for the same result), Fire and cyclopts (less familiar, so more worker mistakes) |
| Models and validation | pydantic 2.14.3 | Coercion plus per-field error messages for the `rejects` table, JSON Schema, and FastAPI uses the same models. It already came in as a typer dependency in the scaffold, and T003 adds it directly. | hand-written dataclasses (no coercion or error reporting), msgspec (measured in T006: its core is 4 to 6 times faster than pydantic's, but the cleaning in front of it caps both and its gain behind the same cleaner is not established, 0.8 to 2.5 times over three runs in T006, and 1.5 to 1.6 times on an export row after T006a, under the 2 times bar, see section 5) |
| Store and query | duckdb 2.0.0 | Section 5. | see section 5 |
| Dataframes | polars 2.1.0, only where SQL is awkward (feature assembly, Parquet metadata). pyarrow 26.0.1 for DuckDB's Arrow conversions. | Lazy, fast, good Parquet support, converts to and from DuckDB without copying. | pandas (heavier and copy-heavy, no one needs it), Dask and Spark (wrong scale). T-items confirm pyarrow is actually required before keeping it. |
| Streaming JSON | ijson 3.6.0 plus stdlib `zipfile` and `gzip` | Dumps can be gigabytes. Hackatime itself streams imports (Oj SAJ, batches of 50,000). On Windows, T007 found that ijson 3.6.0 installs from a wheel and its C backend (`yajl2_c`) is the active one. `iter_items` passes `use_float=True` (ijson returns `Decimal` for fractions otherwise) and a `read_size` that sets ijson's `buf_size`. | `json.load` (memory), DuckDB `read_json` (one object per file is capped by `maximum_object_size` and parsed whole, and a zip needs unpacking anyway) |
| Time zones | stdlib `zoneinfo` plus `tzdata 2026.6` on Windows | `ZoneInfo('Asia/Kolkata')` raised `ZoneInfoNotFoundError` on this Windows machine without `tzdata`. Dependency line: `tzdata; sys_platform == 'win32'`. DuckDB SQL uses its own bundled ICU, verified here. | pytz, pendulum |
| Web API (milestone 7) | FastAPI 0.163.2, uvicorn 0.54.0, httpx2 2.16.2 (test client, dev only; T046 replaced the httpx 0.28.1 recorded here, see decisions.md) | Pydantic models become an OpenAPI spec that generates the frontend's TypeScript types. | Flask (types by hand), Django (heavy), Streamlit, Dash and marimo (repo rules call for an npm frontend, and the zoomable timeline needs custom interaction) |
| Frontend (milestone 7) | Vite 8.3.8, React 19.3.1, **TypeScript 5.9.3 (not 7.0.2, T048: `openapi-typescript` cannot run on 7)**, vitest 5.1.1 with jsdom and Testing Library, openapi-typescript 7.13.0 with openapi-fetch 0.17.0, ECharts 6.1.0 (T050, only the canvas renderer, the custom and scatter charts, grid, tooltip and `dataZoom`, loaded as its own chunk) | ECharts draws on canvas, has `dataZoom` and a `large` mode, and supports custom series for session bands. React is chosen because it is the most familiar stack to later workers. T048 built it: the versions work together except TypeScript 7 (decisions.md, "The frontend toolchain"). | uPlot (great line charts, no bands), vis-timeline (DOM-based, tends to struggle with tens of thousands of items, not tested here), Plotly.js (large bundle), raw D3 (more code to write), Vue or Svelte (no gain) |
| Tests | pytest 9.2.0, hypothesis 6.170.15, syrupy 7.0.2 (snapshots for goldens), pytest-cov 7.1.0, import-linter 2.16 | Section 8. | unittest, hand-rolled golden helpers |
| Lint and format | ruff 0.17.5, already configured | One tool for both. | black, isort, flake8 |
| Docs site (milestone 9) | decide in T063 | `mkdocs-material` resolves to 9.8.1, but I recall its maintainers moving to a successor project in late 2025. That is from memory and unverified, so check before choosing. | choosing now |

Deliberately not added: a logging framework (stdlib `logging` only), a config library (CLI options and env vars are enough), an ORM (SQL is the product), retry helpers, `orjson` (add only if profiling shows `json` is the bottleneck), `platformdirs`.

## 7. Duration engines

### 7.1 Contract

An engine takes a relation holding one subject's heartbeats (a table or view name, narrowed by `window` and `scope`) and returns a **credit table**: one row per heartbeat, saying how many seconds that heartbeat's gap earned. The first heartbeat of each partition has outcome `first` and credits 0 (T014 fixed an earlier "except the first", which contradicted the outcome list). No row order is promised. Totals, per-project breakdowns and per-day numbers are plain SQL aggregates on top of the credit table, so every engine gets them for free and engines differ only in how credit is assigned.

```python
@dataclass(frozen=True)
class EngineParams:
    timeout_s: float | None = None  # None means the engine's default
    group_by: tuple[str, ...] = ()  # heartbeat columns, e.g. ("project",)
    tz: str = "UTC"  # engines that split on local midnight
    window: tuple[float, float] | None = None  # [start, end) epoch seconds
    scope: str = "all"  # named predicate, section 7.2


class DurationEngine(Protocol):
    name: ClassVar[str]
    fidelity: ClassVar[Literal["reference-sql", "reference-code", "documented"]]
    default_timeout_s: ClassVar[float]
    description: ClassVar[str]  # for the CLI: the rule in a sentence, and how far to trust it

    def credits(self, con, relation: str, params: EngineParams) -> DuckDBPyRelation: ...
```

Credit table columns: the `group_by` columns, `seq` (the heartbeat the row is about: the one that ends the gap), `owner_seq` (the heartbeat whose attributes receive the credit), `prev_seq`, `time`, `gap_s`, `credit_s`, and `outcome` (`first`, `joined`, `capped`, `dropped`, `split`). `lost_s = gap_s - credit_s` is derived. `owner_seq` is explicit because engines disagree about ownership: Hackatime credits the later heartbeat of a pair (the row whose `time` is `duration_end`, so `owner_seq = seq`), Wakapi credits the duration that is being extended, which belongs to the earlier one (`owner_seq = prev_seq`). Per-project numbers depend on that. `seq` was added in T019 (decisions.md): `compare` joined on `owner_seq` while both engines credited the later heartbeat, and Wakapi would have paired every gap with the wrong row.

`registry.py` holds `ENGINES: dict[str, DurationEngine]`. The CLI's `--engine` choices come from it. Entry-point plugins are not built until someone needs them.

### 7.2 Engines

| Engine | Rule | Default timeout | Fidelity | Implementation |
|---|---|---|---|---|
| `hackatime` | `credit = LEAST(gap, timeout)` for every gap. `first` credits 0. Order by `(time, seq)`. | 120 s | `reference-sql`: vendored queries (below). R1, R2 and R3 are vendored as `durations/reference/hackatime_ungrouped.sql`, `hackatime_grouped.sql` and `hackatime_by_day.sql`, and `tests/durations/test_reference.py` runs them on DuckDB beside the engine (R3 beside `durations/by_day.py`) over every generated input (T014a, T016a, T017) | SQL in DuckDB (`durations/sql/hackatime_credits.sql`) |
| `wakatime` | `credit = gap` when `gap <= timeout`, else 0 (`dropped`). The `<=` is a reading of "within" in the docs and is flagged as an assumption. | 900 s | `documented`: no open reference. Checked against the FAQ example only. | SQL in DuckDB |
| `wakapi` | Port of `getLive`: `credit = gap` when `dur < timeout`, else 0, where `gap` is measured from the end of the duration being extended, which is the previous heartbeat. A new duration starts on a timeout, a change of project, language, editor, OS, machine, category, AI model, branch or file extension, or a local-midnight crossing (credit 0 across midnight); a cut at a change of hash still credits the gap. The credit goes to the duration being extended, so `owner_seq` is the previous heartbeat. Heartbeats with type `app` and category `ai coding` are removed first. | 600 s | `reference-code`: the Go excerpt is in `durations/wakapi.py`, `tests/durations/wakapi_port.py` is a literal port of the whole loop, and every generated input is run through both (T019). The Go is read, not run. | SQL in DuckDB (`durations/sql/wakapi_credits.sql`), see below for why it is a query and not a loop |

The three Hackatime queries to vendor from `heartbeatable.rb` (blob `d033bd27`), each as its own `.sql` file under `durations/reference/`:
- **R1** ungrouped `duration_seconds`: `LAG(time) OVER (ORDER BY time, heartbeats.id)` fed through `with_capped_duration` (`CASE WHEN duration_start IS NULL OR duration_end IS NULL THEN 0 ELSE LEAST(duration_end - duration_start, timeout) END`). Vendored in T014a. The method begins with `scope.with_valid_timestamps`, so **every** call, whatever the scope, drops times outside `[0, 253402300799]` before gaps are measured. The port first applied that range only under the `with_valid_timestamps` scope and credited 140 s where the query credits 10 s on a relation with a negative and an enormous time (decisions.md, T014a). Heartline's own importer cannot store such a time (the accepted band is `[1e9, 2e9)`), so the difference showed only on a relation built by hand.
- **R2** grouped `duration_seconds`: the same with `PARTITION BY group_expr`. Used for per-project and per-day totals. Gaps across groups credit nobody, so the group totals can sum to less than R1 (a at 0, b at 100, a at 200 gives 120 against 200), and a gap inside a group can span another group's heartbeats, so they can also sum to more (a at 0, 20, 40 and b at 10, 30 gives 60 against 40). T016 found the second case: a "group totals never exceed R1" property would be false. Vendored in T016a, which settled four things from the text. (1) The group expression is `quote_column_name(column)`, or the raw text when it contains a parenthesis, so a SQL expression is a legal group. (2) A NULL group is a group: `PARTITION BY` and `GROUP BY` put NULLs together and nothing filters them, so the T016 assumption was right. (3) Each group's total is cast to integer on its own, so the per-group whole seconds do not add up to the rounded total. (4) More than one group value raises `NotImplementedError`; heartline's several-column `group_by` is its own generalisation. **`daily_durations` is this same branch with the group expression `DATE_TRUNC('day', to_timestamp(time) AT TIME ZONE '<zone>')`, so it partitions by local day:** the first heartbeat of each day earns 0 and a gap across midnight is credited to nobody. heartline's `group_by=("day",)` with `EngineParams.tz` is that expression cast to a DATE (a zone unknown to `zoneinfo` is refused, where upstream falls back to UTC with a warning), and the tests compare it with upstream's text and with Python's `zoneinfo` over a year of daylight saving changes.
- **Streaks (T026, `sessions/days.py`, `heartline days`).** `daily_streaks_for_users` walks back from the user's local today. A local day is *active* when `ROUND(running sum of capped gaps) >= STREAK_DAY_SECONDS` (900, `15.minutes`) over the day's heartbeats, where the gaps are `LEAST(COALESCE(time - LAG(time), 0), heartbeat_timeout_duration)` inside `[local midnight, next local midnight)`. That is the R2 day grouping's per-day total, so heartline gets the days from `group_by=("day",)` and rounds half to even (`server_integer`, the Postgres `ROUND(double precision)` assumption of 7.3). The heartbeats looked at are `where.not(category: "browsing")` (`category != 'browsing'`: **a NULL category is excluded too**), `with_valid_timestamps`, and with `exclude_browser_time` also `excluding_browser_time`; the scopes `streak_days` and `streak_days_without_browsers`. The walk (a recursive CTE over `users`, so the zone is the user's) adds a row for yesterday always, and for each earlier day only if the day after it was active, then returns `MAX(back) - 1 + (1 if today is active)`: the active days in a row ending yesterday, plus today if it is active. `STREAK_MAX_DAYS = 1000` stops the walk at `back = 1000`, so the longest streak is 999 days plus today. `now` is `Time.current`, so the streak depends on when it is asked: `heartline days --as-of` fixes it.
- **Wakapi's `getLive` loop (T019, run 006), from `vendor-src/wakapi/{services/duration.go, models/duration.go, models/heartbeat.go}`.** Heartbeats arrive in time order (`StreamAllWithinExcludingHeartbeats`, whose repository is not vendored: the order is assumed, and heartline breaks ties by `seq`); the first starts a duration; for each next one `dur = next.time - (latest.time + latest.duration)` if it is the same local day (`datetime.BeginOfDay` in the user's zone) as the current duration's start, else 0; `latest.duration += dur` if `dur < timeout`, else `heartbeatPadding` (0); a new duration starts if `dur >= timeout` or the group hash differs or the day differs, otherwise the heartbeat joins it. So a gap is credited to the duration being extended (the earlier heartbeat's), a gap across local midnight earns 0, and the comparison is strict. Read from the models, replacing a model's summary: the group hash is `hashstructure` over `Duration`'s exported fields minus those tagged `hash:"ignore"` (`User`, `Time`, `Duration`, `NumHeartbeats`, `GroupHash`) and minus `HashInclude`'s list (`Time`, `Duration`, `NumHeartbeats`, `GroupHash`, `ID`, `Timeout`, and `Entity` when `excludeEntity` is set), which leaves `UserID`, `Project`, `Language`, `Editor`, `OperatingSystem`, `Machine`, `Category`, `AIModel`, `Branch`, `Extension` and (only with a project-details filter) `Entity`; `Extension` is the last one or two dot-separated parts of the file name (the part after the last `/` or `\`, and nothing when there is no dot); `ExcludeFromDurations` is the single filter `type = app` and `category = ai coding`; the default timeout is `600000000000` ns (`Duration.Timeout`'s default), ten minutes. **A test reads the hashed field set out of the Go struct**, so the summary's list can not drift from the source again.
- **Why the engine is a query and not the loop T019 asked for.** Every step of the loop depends on `latest`, but `latest.time + latest.duration` is always where the previous heartbeat was (each of the four branches leaves the new `latest`, or the extended one, ending at the current heartbeat), `latest`'s start is on the previous heartbeat's local day (only same-day heartbeats join a duration), and `latest.GroupHash` is the previous heartbeat's (only equal hashes join). So the outcome of heartbeat `i` is a function of heartbeat `i - 1` and `i`, which is a `LAG`, and the stateful loop would only have cost a Python round trip per row and a way to hand the result back to DuckDB. The claim is not left to that argument: the loop is ported literally in `tests/durations/wakapi_port.py`, keeping `latest`, and a Hypothesis test checks the query against it (totals, totals per owner's project and per local day, and the number of durations), with the generated times anchored just before a local midnight in the drawn zone and walks that change one hashed field at a time. Each of the rules (strict boundary, midnight, hashed field, extension, exclusion, owner) was mutated in the SQL and failed at least one test. The port counts in floats where Go counts in integer nanoseconds, which agree on the tests' dyadic times.
- **Not modelled, on purpose.** Wakapi's ingest and settings are not `getLive`: times are not rounded to the millisecond Wakapi stores (a difference of under a millisecond per duration, since the credited gaps telescope), `Sanitize` is not applied (it defaults a missing category and canonicalises names, so a NULL category stays NULL here and hashes as empty), language mappings are not applied, and the zone is `EngineParams.tz` where Wakapi uses the user's. The entity is ignored in the hash, as `getLive` does for any request without a project-details filter.
- **Two more per-project computations exist.** `attributed_durations_by(scope, field)` runs the ungrouped `LAG` over the whole scope and attributes each gap to the later heartbeat's `field`, dropping NULL and empty buckets: that is the ungrouped credit table summed by `owner_seq`'s column. T025 vendored it as `durations/reference/hackatime_attributed.sql` (header, fragment tests in `test_provenance.py`) and `tests/sessions/test_breakdown.py` holds `heartline breakdown --attribution owner` to it on generated heartbeats, so the claim is tested; heartline shows the NULL bucket as a `(none)` row where the query drops it. `daily_activity_summary_rows` partitions by local date with `LEAD`, so a gap belongs to the earlier heartbeat's project and model; it is read from the Ruby and not vendored as a reference. Neither is `group_by`, and a per-project total depends on which of the three the server's dashboard used (`heartline breakdown` offers the first two: `group` and `owner`).
- **R3** `durations_by_day`: `LEAST(COALESCE(time - LAG(time) OVER (PARTITION BY user_id ORDER BY time, heartbeats.id), 0), timeout)`, day = `FLOOR((time - range.begin) / 86400)`, and the 7 day range limit. Vendored in T017, which corrected three things the first reading (a model's summary) had wrong or missing. (1) **Only the AI seconds are per day.** The result per user is `[other, [ai_day_0, ...]]`: `other` is one total of every gap that is not `ai coding`, over the whole range, and the AI seconds are split into one column per 24 hour slice (`days = ceil(length / 86400)` of them, at most `DURATION_MAX_DAYS = 7`, else `ArgumentError`). The docstring says the seconds add up to `duration_seconds` over the same range. (2) **A NULL category is in neither column**: `ai` is `category = 'ai coding'`, NULL for a NULL category, and both `FILTER (WHERE NOT ai)` and `FILTER (WHERE ai AND day = k)` drop NULL, so that gap is lost and the sum can fall short of R1. Hackatime's ingest defaults a missing category, so on the server this does not happen; heartline's wakatime-cli rows can have none. (3) **Slices count from the start of the range, not from local midnight**, and a heartbeat exactly at the end of a whole-day range falls in slice `days`, which has no column, so an AI gap ending there is lost from every column. These slices are not `group_by=("day",)`.

**Scopes.** `EngineParams.scope` selects a named predicate that mirrors a Hackatime scope, from `heartbeatable.rb`: `all`, `coding_only` (`category = 'coding'`), `with_valid_timestamps` (`time >= 0 AND time <= 253402300799`), `excluding_browser_time` (`editor IS NULL OR LOWER(editor) NOT IN (arc, brave, chrome, chromium, edge, firefox, floorp, librewolf, microsoft-edge, opera, opera-gx, safari, vivaldi, waterfox, zen)`, a whole-name match on the lowercased editor, and a test compares the list with the Ruby) and `leaderboard_eligible` (`category IN ('coding', 'ai coding')`, `excluding_browser_time`, `project IS DISTINCT FROM '<<LAST_PROJECT>>'` so a heartbeat with no project passes, valid timestamps). `no_ai_coding` (`category <> 'ai coding'`) is from `Api::V1::StatsController#user_stats`, see "The stats controller" below. Hackatime's default scopes also drop soft-deleted rows and rows matching `HeartbeatExclusion.visibility_predicate`, and its `duration_seconds` applies `with_valid_timestamps` first whatever the scope, as the engine does.

**Heartbeat exclusions (T015a, run 005).** Read from `vendor-src/hackatime/app/models/heartbeat_exclusion.rb` and `app/models/heartbeat.rb` (commit `64955ee0`), which replaces the model's account that run 004 had through WebFetch. **An exclusion hides heartbeats from every read, so it changes a total, and the server's own totals and rows both leave them out.**
- **What the file says.** "A rule that hides a user's heartbeats from every read without deleting them." A rule belongs to one user, may name one project, and may have a `[starts_at, ends_at)` range (`MATCH_CONDITIONS_SQL`: same `user_id`, `revoked_at IS NULL`, `project IS NULL OR project = heartbeats.project`, `time >= EXTRACT(EPOCH FROM starts_at)` when `starts_at` is set, `time < EXTRACT(EPOCH FROM ends_at)` when `ends_at` is set). A project rule never matches a heartbeat with no project, because `project = NULL` is not true in SQL. `kind` is `poison` (needs `ends_at`, no `project`: a cutoff, which `poison_cutoff` resolves from an admin's date to the start of the next local day in the user's zone, never in the future) or `project_deletion` (needs a `project`). Revoking a rule (`revoke!` sets `revoked_at`) makes its heartbeats count again and keeps the rule as history.
- **Where it enters.** `Heartbeat` declares two default scopes, `where(deleted_at: nil)` and `where(HeartbeatExclusion.visibility_predicate)`, which is `NOT EXISTS (SELECT 1 FROM heartbeat_exclusions WHERE <match>)` (`VISIBLE_SQL`). `with_deleted` and `with_excluded` remove them one at a time. `duration_seconds(scope = all)` builds on the relation it is given, which carries both scopes, so the predicate acts before `LAG`: a hidden heartbeat does not split a gap, it is not there. `with_capped_duration` reads `unscoped.from(...)` and so does not filter again. This last step is Rails behaviour and not text in the vendored files. The guard `unguarded_heartbeat_sql?` is documented in the model as something "the test suite raises on"; its initializer, `config/initializers/heartbeat_visibility_guard.rb`, is not vendored, so run 004's description of it (test-only) is unconfirmed here.
- **The export reads through the same scopes.** `HeartbeatExportJob` takes `user.heartbeats` for both the rows (`find_each`) and `export_info.total_heartbeats` and `export_info.total_duration_seconds` (`heartbeats.count` and `heartbeats.duration_seconds`). So hidden and soft-deleted rows are absent from an export and from the server's total in it, which means heartline's R1 over an export's rows agrees with `total_duration_seconds` apart from the time resolution (below). `user.heartbeats` is a plain `has_many :heartbeats` (`app/models/user.rb`, read in run 006, no block and no `unscope`), so it carries `Heartbeat`'s two default scopes and the premise holds. Still unseen: the initializer that guards unscoped heartbeat queries, and a real export.
- **Consequences.** An exclusion cannot make a `verify` mismatch on a listing or an export, since the rows and the total come from one relation in both. heartline cannot see rules or hidden rows, so it cannot tell whether a user has any. `total_duration_seconds` in every export is a second oracle next to the listing's `total_seconds` (backlog T022a), with one catch: `export_row` writes `time` as `Time.at(hb.time).iso8601`, whole seconds, while the server's total is computed from the full float times, so an export can differ from its own `total_duration_seconds` by up to a second per gap.

**The stats controller (T016b, run 006).** Read from `vendor-src/hackatime/app/controllers/api/v1/stats_controller.rb` (under `api/v1/`, not `app/controllers/`). `no_ai_coding` exists only in `user_stats` (`params[:no_ai_coding] == "true"`) and means a different thing in each of its branches:
- **`total_seconds=true`, no `boundary_aware`:** `query.where.not(category: "ai coding")`, then `query.duration_seconds`. The relation is `time >= start AND time < end` (floats), the same half-open window as the engine's. Rails writes the filter as `category != 'ai coding'`, so a NULL category is dropped too. **This is the `no_ai_coding` scope.** It acts before `LAG`, so a dropped heartbeat does not split a gap (tested against the reference query on a relation filtered the same way).
- **`total_seconds=true&boundary_aware=true`:** `Heartbeat.duration_seconds_boundary_aware` (in `heartbeatable.rb`) with `excluded_categories` of `browsing`, `meeting`, `communicating` and, under the option, `ai coding`. That function drops them with `NOT (LOWER(category) IN (...))` (case-insensitive, NULL out), uses the last heartbeat before the window as an anchor so the first gap is measured, and sums only gaps that end at or after `start`. It is a different computation. Not implemented.
- **No `total_seconds`, and `test_param=true`:** the option becomes `exclude_categories` for `WakatimeService`, which is not vendored. What it does with them is unknown.
- **`unique_total_seconds`** (only with `features=projects` and `filter_by_project`): `coding_only.with_valid_timestamps` rows in `time, id` order, then `unique_heartbeat_seconds`, which adds a gap only when `0 < gap <= 120` and adds nothing for a longer one (no cap), and truncates the sum with `to_i`. It is a fourth Hackatime duration rule, nearer WakaTime's "within the timeout, else nothing" than R1's cap. Not implemented (backlog T016c, optional).
- **`show`** (admin API key): `Heartbeat.where(time: start_date..end_date)` with an optional user, then `duration_seconds`: R1 over a range that includes both ends.

**Defaults and boundaries.** Each engine's default timeout comes from its source. `--timeout` overrides any of them, so `hackatime` with 900 s and `wakatime` with 120 s are both expressible and show the rule difference without the timeout difference. Hackatime's `LEAST` has no boundary case. Wakapi's is strict `<`. WakaTime's is unknown.

### 7.3 How exactness is checked

Five layers, strongest last. A layer a worker cannot build is stated, not skipped.

1. **Executable spec, tests only.** About ten lines of plain Python: sort by `(time, seq)`, sum `min(t[i] - t[i-1], timeout)`. It is obviously correct, so it is the thing the SQL port is held to. Hypothesis generates heartbeat lists with ties, duplicates, zero gaps, gaps of exactly the timeout, gaps far above it, one heartbeat and none, shuffled input and shuffled `seq` among equal times. The SQL engine and the spec must agree with `==`, no tolerance. This works because the generated times are multiples of `1/1024` second: at epoch magnitude (about 2^31) that needs 41 mantissa bits of 53, so every difference and every partial sum is exactly representable and summation order cannot matter.
2. **Hand-computed goldens**, at most a dozen heartbeats each, with the arithmetic written in a comment above the expected value: empty, single, ties, gap of exactly 120 s and of 120.001 s, a 3 hour gap (credits 120), grouped by an interleaved project (shows the lost gap), a day boundary in `Asia/Kolkata` for R2 and R3, the 8 day range error, the WakaTime FAQ example at 10, 15 and 30 minute timeouts, and Wakapi traces done line by line against the Go loop.
3. **Vendored-fragment check.** Each reference `.sql` file starts with a header naming the upstream repo, commit, blob SHA, Ruby method, the fetch date and the exact substitutions made (`#{timeout}` to a parameter, the scope to a relation name, `::integer` removed). A test asserts that the Ruby SQL fragments copied from the raw file appear in the `.sql` after whitespace normalisation, so a later edit cannot silently change the query.
4. **Oracle fixtures.** The Hackatime API listing carries the server's own `total_seconds` for a window. `heartline verify <listing.json>` imports the listing, runs R1 on the same window and reports the difference. Unit tests use a synthetic listing with `total_seconds` computed from the spec. A real listing needs the user's API key, which heartline never uses (project.md non-goal), so the user fetches it with `curl` and runs `verify` locally. A real listing can only be committed as a test fixture after it has been through the privacy export. Redaction leaves `time` untouched, so the total still holds.
5. **Optional Postgres job in CI.** The vendored SQL, unmodified except for the parameter substitutions, runs on a real Postgres against a small `heartbeats` table, and its results must equal the DuckDB port on every golden and property input. Tests skip unless `HEARTLINE_PG_DSN` is set. This is the only way to settle the remaining Postgres-versus-DuckDB questions.

**Rounding.** The server total is `SUM(...)::integer` over float seconds. The vendored SQL drops the cast and Python applies `round()`, which rounds half to even. Observed on duckdb 2.0.0 here: casting a DOUBLE of 0.5, 1.5, 2.5 gives 0, 2, 2 (half to even), while casting a DECIMAL sum of 0.5 gives 1 (half away from zero). So `time` is DOUBLE, never DECIMAL, and a test pins both behaviours. That Postgres rounds `float8::integer` half to even is an assumption, settled by the Postgres job.

**Ties.** Within a partition equal timestamps give zero gaps, so the total depends only on the multiset of times and not on how ties are ordered. `seq` therefore matters only for deterministic per-heartbeat output, and a property test permutes `seq` among ties and expects the same total.

**Explaining differences (T021).** `compare(a, b, params)` joins two credit tables by heartbeat (a full outer join on `seq`, so a heartbeat only one engine has pairs with a missing outcome) and reports, per `(outcome_a, outcome_b)` pair, the count and the seconds, for example `(capped, dropped)`: Hackatime credited the timeout where Wakapi credited nothing. Grouped Hackatime credits pair differently from the global order, so comparison runs ungrouped. Worked example: [durations.md](durations.md). The engine SQL takes the timeout and the window as DOUBLE literals and not as bound parameters, because DuckDB will not join two relations that bind the same parameter name (decisions.md, T021).

## 8. Test strategy

Gate before every commit: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`. Tests run offline, deterministically, in well under a minute, and never touch real data.

**Ground rules.**
- A `conftest.py` autouse fixture makes `socket.socket.connect` raise, so a test that tries the network fails loudly.
- Every database test gets its own DuckDB file under `tmp_path`. No shared state.
- Fixtures are synthetic and say so. Each `tests/fixtures/<format>/README.md` states what the fixture is shaped from (the source file and commit from section 1) and lists which fields are `?` readings. Real exports are never committed. The `.gitignore` already blocks `*.duckdb` and `/data/`.
- Containers (zip, gzip) are built from the plain JSON fixtures at test time in `tmp_path`, so the repo holds only text.
- `tests/factories.py` has `heartbeat(**overrides)` and the Hypothesis strategies (`dyadic_times()`, `heartbeat_lists()`).

**Layers.**
1. **Unit tests**, mirroring `src/heartline`.
2. **Golden fixtures.** For each input format, one or more fixture files plus a syrupy snapshot of the canonical rows after import. Update with `uv run pytest --snapshot-update` and review the snapshot diff in the commit. Goldens for engines are hand-computed expected numbers, not snapshots (section 7.3), because a snapshot only proves the code still does what it did.
3. **Property tests (Hypothesis)**, where an invariant exists:
   - `normalize_time`: seconds in the band are unchanged, `value * 1e3`, `* 1e6` and `* 1e9` normalise back to it, anything outside every band is rejected.
   - Ingest: importing a batch twice inserts nothing, and importing it in any split equals importing it whole. Reading a file gives the same rows for any read buffer size.
   - Engines: equal to the executable spec (section 7.3), invariant under input shuffle, under permuting `seq` among ties, and under shifting every time by a constant.
   - Sessionizer: sessions partition the heartbeats, are ordered and disjoint, every internal gap is at most the threshold, every boundary gap is above it.
   - Privacy: the pseudonymiser is deterministic, collision-free on the test sample, keeps path depth and the final extension, and engine totals and sessions are unchanged by redaction.
4. **CLI tests** run in process with Typer's `CliRunner` against a temp database, asserting exit code, output and database state.
5. **Architecture tests**: the import-linter contracts from section 4, and a schema-sync test (pydantic `Heartbeat` fields against `information_schema.columns`).
6. **Web**: FastAPI `TestClient` against a temp database. Frontend: vitest unit tests. A smoke test checks that the built `index.html` ships in the wheel.
7. **Slow tests** carry `@pytest.mark.slow` and are excluded by default (`-m "not slow"` in `addopts`, marker registered because `--strict-markers` is on). They hold the benchmarks in `tests/benchmarks/` and assert only generous ceilings, and each prints its numbers. Run them with `uv run pytest -m slow -s tests/benchmarks`. `HEARTLINE_BENCH_ROWS` sets the stored row count of the insert benchmark (default 5 million, 500,000 is a quick check that takes about 30 s). The msgspec comparison skips unless msgspec is supplied: `uv run --with msgspec pytest -m slow -s tests/benchmarks/test_validation_alternatives.py`. Pytest's output file only shows progress lines in batches when run in the background, so read it a minute after it starts.
8. **Optional Postgres oracle** (section 7.3), skipped unless `HEARTLINE_PG_DSN` is set.

**Hypothesis settings.** A `ci` profile with `derandomize=True` and 200 examples, a local default of 100. The `.hypothesis/` directory is gitignored. A failing example found by Hypothesis becomes an explicit `@example(...)` in the same commit that fixes it.

**Coverage.** `pytest-cov` reports only. Target 90% for `durations/`, `ingest/` and `privacy/`. No repo-wide gate until T065.

**First contact with real files is the biggest risk.** Every parser here was written from reading source code, not from a real file. When a worker or the user runs `heartline import` on a real export, the result must be zero rejects or each reject explained. Every surprise goes into `docs/formats.md` (created in T008) together with a minimal synthetic fixture that reproduces it.

## 9. Privacy and redaction

**Threat model.** Data leaves the machine in three ways: a heartbeat or feature export shared with a reviewer or a model trainer, a dashboard screenshot, and a fixture committed to a repo. Heartline protects those three. It does not protect the local DuckDB file (it is the user's machine), and the dashboard binds to `127.0.0.1` only and has no authentication.

**Principle: redact at the export boundary, never in place.** The database keeps raw data. Export functions read raw rows and write redacted output. The `privacy` package never issues `UPDATE` or `DELETE` on stored heartbeats.

**Every column has exactly one class**, declared in `privacy/fields.py`. A test fails if a column of `heartbeats` or `imports` has no class, so a new column cannot be forgotten.

| Class | Columns | Treatment |
|---|---|---|
| identifying | `entity`, `project`, `branch`, `machine`, `dependencies`, `ai_session`, `source_row_id`, `subject`, `imports.file_name`, `rejects.raw`, `imports.meta` | pseudonymised or dropped |
| quasi-identifying | `time`, `created_at`, `user_agent`, `editor`, `operating_system`, `ai_model`, `ai_subscription_plan` | kept by default, with options, see below |
| structural | `type`, `category`, `language`, `is_write`, `origin`, `source_format`, `seq`, `lineno`, `lines`, `cursorpos`, `line_additions`, `line_deletions`, `project_root_count`, every other numeric and token column | kept |

**Pseudonymisation.** `HMAC-SHA256(salt, namespace + 0x00 + value)`, first 16 hex characters, prefixed with a readable tag (`proj-`, `br-`, `seg-`). The namespace is per field, so the same string in `project` and `branch` does not link. 64 bits keeps the collision chance near 10^-8 at a million distinct values.
- **Paths** (`entity` for file and app types): split on `/` and `\`, pseudonymise each directory segment, pseudonymise the stem of the last segment and keep its final extension, join with `/`. Depth and extension survive, which keeps entity-switching, directory-revisit and extension-mix features computable. Drive letters and home-directory prefixes are replaced by a fixed token.
- **URLs and domains:** the host is pseudonymised as one unit. Path, query and fragment are dropped, because they carry tokens and ids. No public-suffix list is used.
- **`project`, `branch`, `machine`, `dependencies`, `ai_session`:** whole-value pseudonyms. NULL stays NULL. Hackatime's `<<LAST_PROJECT>>` is kept. A configurable allow-list (`main`, `master`, `develop`, `dev`, `trunk`) keeps branch names that identify nothing.
- **`user_agent`:** parsed with the user-agent parser and re-emitted with only the wakatime-cli version, OS family and architecture, and editor and plugin names and versions. Kernel strings and anything unparsed are dropped, and an unparsable value becomes one pseudonym.
- **`subject`:** `subject-<pseudonym>` unless `--subject-label` is given.

**Salt.** 32 random bytes from `secrets`, written once by `heartline privacy init` to `heartline.salt` beside the database (override with `--salt-file` or `HEARTLINE_SALT_FILE`), gitignored. File mode 0600 where the OS honours it. Windows largely ignores POSIX modes, so the docs say so rather than implying protection. The same salt makes exports linkable to each other, which is needed when combining several exports of one subject. A new salt makes them unlinkable. Every export report carries `salt_id`, the first 8 hex characters of the SHA-256 of the salt, so a reader can tell whether two exports are linkable without the salt leaving the machine.

**Time.** Unchanged by default, because durations, gaps and time-of-day features need exact times. Two opt-in options: `--shift-weeks N` shifts every timestamp by `N * 604800` seconds, which preserves weekday, gap structure and, outside DST transitions, the local clock hour. `--whole-seconds` truncates to whole seconds, the same resolution a Hackatime export already has. Both are documented as reducing, not removing, fingerprinting.

**Leak scan.** Every redacted export is checked before it is written. The redacted rows go to a temporary table and the scan runs over its string columns in SQL. The scan has two parts. First, a literal pass: every distinct original value of an identifying column, every path segment of at least 4 characters not on a common-token allow-list (`src`, `lib`, `test`, `index`, ...), the operating-system user name and host name from `getpass` and `socket`, case-insensitive substring match. Second, a pattern pass: email addresses, IPv4 and IPv6 addresses, `C:\Users\<name>`, `/home/<name>`, `/Users/<name>`, WakaTime API keys (`waka_` plus a UUID), long hex or base64 tokens, and URLs with query strings. Any hit aborts the export and nothing is written, so there is no leaked file to clean up. `heartline privacy scan <file>` runs the same checks on any JSON or Parquet file, for files that did not come from heartline.

**Report.** Each export writes `<name>.report.json` beside it: heartline version, options, `salt_id`, per-column counts of values changed and distinct values, and the scan result.

**Default is safe.** Export commands redact unless `--raw` is passed. `--raw` prints one line saying the output contains unredacted identifiers.

**What this does not do.** Pseudonymised is not anonymous. Time-of-day habits, cadence, project structure and file-type mix still fingerprint a person. The secret salt blocks dictionary guessing of project and path names, but if the salt travels with the data, names can be recovered by guessing. `docs/privacy.md` (T058) states this plainly and says what not to share.

**Rejected.**
- Plain SHA-256 without a key: project names and path segments are low entropy and trivially guessable.
- k-anonymity or differential privacy: there is no sensible formulation for one person's timeline, and it would give false assurance.
- Reversible encryption or format-preserving encryption: a key that can undo the redaction is a liability and nothing needs it.
- Random tokens with a stored mapping table: needs state that can leak, where HMAC is stateless and consistent.
- A public-suffix library (`tldextract`): extra dependency and cached or networked data, for little gain over hashing the whole host.
- Dropping `entity` entirely: it would lose switching and revisit features.

## 10. Transcript bridge and features

### Transcript bridge (milestone 4)

- **Input.** Claude Code transcripts, `*.jsonl` under a directory the user passes with `--root` (including `subagents/agent-*.jsonl`). Heartline never assumes a home directory.
- **Predictor.** `transcripts/predict.py` mirrors the eligibility and emission rules of `pkg/ai/claude.go` at wakatime-cli `v2.28.4`, as summarised in [hackatime-tracking.md](hackatime-tracking.md): a tool result needs `toolUseResult`, file heartbeats are backdated to the line's own timestamp, Bash and Grep become app heartbeats relabelled to the last file entity, user prompts become app heartbeats with `ai_prompt_length`, subagent prompts have length 0, and the parent's Agent tool result emits nothing. Category is `ai coding`. T001 read `ai.go` and `claude.go` only at function level, so T028 reads `claude.go` in full and writes `docs/claude-parser-rules.md` before any predictor code exists.
- **Output.** Predicted heartbeats are stored with `source_format = 'claude-predicted'` under their own `subject`, so engines, sessions and features treat them like any other data. They never mix with observed rows unless a command asks for both.
- **Validation.** Predicted against observed: import the Hackatime export of a run window, match predicted and observed heartbeats by entity and by time within a tolerance, and report precision and recall per run. A predictor that is not measured against real server data is a guess.
- **Labels.** `runs.jsonl` has one `start` event (`run_id`, `at`, `task`, `model`, `mode`, `claude`, `wakatime_cli`) and one `end` event (`run_id`, `at`, `session_id`, `exit_code`, `is_error`) per worker, UTC. A run window is `[start.at, end.at]` and the label is `mode` (`autonomous`). The parser tolerates a missing `end` (a crashed run) and ignores unknown keys, because `scripts/agent.sh` owns the format and heartline never writes to the file.
- **Join key.** Time alone is not enough: the scheduler session and the user's own work can fall inside a worker's window. If `ai_session` on observed heartbeats equals the Claude `session_id` in the `end` event, that is the precise key. That equality is unverified on data. **What T028 and T034 settled and did not:** the parser sets `ai_session` from the `sessionId` of the transcript's lines (the file name until a line names one, rules sections 4 and 9), which is Claude Code's session id, so for the main transcript of a run it should be what the headless run reports as `session_id`; whether a subagent's lines carry the parent's `sessionId` is Claude Code's choice (rules 12.2, item 4). **The equality itself is unverifiable here: the repository holds no observed heartbeats, only the tool that checks them.** `transcripts/verify.py` counts, for each run window, the observed heartbeats that have the run's `session_id`, another `ai_session`, or none, and `SessionKey.holds` says whether every session that is there is the run's (None when none is there, which is no evidence). The first real Hackatime export of a run window decides it, and `heartline runs validate` (T034a) prints those counts for every saved run beside the predictor's precision and recall. Until it does, joins use the window, and the report states the share of heartbeats in each window that could not be attributed by session. Contamination is measured, not assumed to be zero.
- **Parser version.** The heartbeat signature depends on the wakatime-cli version, which `runs.jsonl` records per run. It is carried through to features as `wakatime_cli`.

### Features (milestone 5)

- **Unit** is the session, from the sessionizer (default gap threshold set in T023).
- **Registry.** Each feature is `(name, version, dtype, definition, SQL)` in `features/groups/`. The definition is a sentence a reviewer can read.
- **First set.** Timing: heartbeat count, wall seconds, credited seconds per engine, credit ratio, gap p50, p90 and p99, gap coefficient of variation, fraction of gaps at or above the Hackatime cap, rate per minute. Prompt and AI: prompt count, prompt length mean and max, offset of the first prompt, `ai_line_changes` and `human_line_changes` sums, token sums, write ratio, app-heartbeat ratio. Entity: distinct entities, entity switches per minute, revisit rate, extension entropy, project switches. Time of day: local start hour, night share, weekday, active-hours fraction (T038 built what the first draft called the active-span fraction, decisions.md).
- **Built so far (T035).** `features/registry.py` has `Feature(name, version, dtype, definition, sql)`, which refuses a name that is not a plain lower case identifier, a dtype other than `BIGINT` or `DOUBLE` and a definition that is not one sentence. `features/groups/timing.py` is the first group and `features/groups/__init__.py` (`all_features()`) is the one place a group is registered. `features/assemble.py` has `feature_rows` (one row per heartbeat: the sessionizer's `session`, `gap_s` and `starts`, every stored column, and `credit_<engine>` for each registered engine) and `session_features` (`SELECT session, CAST(<sql> AS <dtype>) AS <name> ... GROUP BY session`). A feature's SQL is an aggregate over those rows, which SQL expresses for the timing group, so `polars` was not added. `features` is a sibling of `transcripts` in the import-linter contract. Features are computed with every engine at its own default timeout, whatever timeout the params carry.
- **Timing group.** `heartbeats`, `wall_s`, `credited_s_<engine>` and `credit_ratio_<engine>` for each engine, `gap_p50_s`, `gap_p90_s`, `gap_p99_s`, `gap_cv`, `capped_gap_fraction` and `rate_per_min`. The gaps of a session are the gaps between its consecutive heartbeats: the gap into its first heartbeat belongs to no session, so a session of one heartbeat has no gaps and every feature built on them is NULL, as is a ratio or a rate over a wall time of 0. Percentiles interpolate linearly, `gap_cv` is the sample standard deviation over the mean, `capped_gap_fraction` counts gaps at or above 120 s, and `rate_per_min` is gaps over wall minutes (decisions.md).
- **Prompt and AI group (T036).** `prompt_count`, `prompt_length_mean`, `prompt_length_max`, `first_prompt_offset_s`, `ai_line_changes_sum`, `human_line_changes_sum`, `ai_input_tokens_sum`, `ai_output_tokens_sum`, `write_ratio` and `app_heartbeat_ratio`. A prompt is a heartbeat with `ai_prompt_length` above 0 (Hackatime stores an omitted zero as NULL, claude-parser-rules.md 12.1), whatever its type, because the relabel puts most prompts on a file entity and folds neighbours (a folded pair counts once). A sum of nothing is 0. The cached input token count has no feature: Hackatime has no column for it. The `prompt_count == 1` caveat is in that feature's definition.
- **Entity group (T037).** `distinct_entities`, `entity_switches_per_min`, `revisit_rate`, `extension_entropy` and `project_switches`. A feature that has to look at the heartbeat before it uses an `InputColumn` (`registry.py`: a name and a per-heartbeat SQL expression, which may use a window over `SESSION`), which `assemble.feature_rows` adds last and a group lists in `COLUMNS` (`groups.all_columns()`). The entity group's are `prev_entity`, `prev_project`, `entity_seen_before` and `extension`. A switch needs both entities known and never spans two sessions; a revisit is a switch to an entity the session has already visited, so `revisit_rate` is over switches and not over heartbeats; the extension is Go's `filepath.Ext` of a `file` entity, lower case (decisions.md).
- **Time-of-day group (T038).** `start_hour_local` (fractional hour of day of the first heartbeat), `night_share` (heartbeats from 22:00 up to, not including, 06:00), `start_weekday_local` (1 Monday to 7 Sunday) and `active_hours_fraction` (of the 24 clock hours, how many have a heartbeat). Local time is `local_time`, a base column of `feature_rows` (`to_timestamp(time) AT TIME ZONE <params.tz>`), so these features depend on `--tz`, daylight saving included, and `feature_rows` refuses an unknown zone. The session starts at its first heartbeat in time, which on the night the clocks go back is not the smallest wall clock. Goldens cover a session across Kolkata midnight, a weekday that changes with the zone, the night boundaries, and New York's spring-forward and fall-back.
- **Output (T039, raw).** `heartline features export OUT.parquet` writes one row per session: `assemble.META_COLUMNS` (`subject`, `session_id`, `start_time`, `end_time`, `feature_version`, `heartline_version`) and then every feature in registry order, each in its dtype. `session_id` is the session's number within the subject, from 0, and `start_time` and `end_time` are epoch seconds like the sessions table (the first draft said `start` and `end`, which are awkward in SQL: `end` is a keyword). `feature_version` is the registry's `fingerprint`, twelve hex digits over every feature's name, version, type and SQL and every input column, so a file says which definitions made it. The file's key-value metadata has the same `feature_version`, `heartline_version`, the session threshold, the zone, the scope and `features`, a JSON list of every feature's name, version, dtype and definition. It refuses to replace a file that exists unless `--overwrite`, and writes nothing on an error. With `--runs` (T040) the features are computed inside each saved run's window and the table gains `run_id`, `label` and `wakatime_cli` after the identity columns (`features/labels.py`: `RunWindow`, `labelled_table`); `session_id` then counts from 0 within the run. The export is raw and says so; the redacting exporter is T057. `features/split.py` (`split_runs`) splits runs, never sessions, stratified by label and deterministic. The leakage guards are tests (`tests/features/test_leakage.py`): no feature is named like or reads `run_id`, `ai_session`, `subject` and the other identifying columns, and shifting every time by four whole weeks changes no feature. docs/features.md lists every feature, and a test checks its table against the registry. `ai_session` is not used for the join, since the equality is still unmeasured (T034b).
- **Leakage guards.** `run_id`, `ai_session`, `subject` and absolute timestamps are never features. Train and test splits are by run, never by session, because sessions of one run are not independent. A feature that the labelling process fixes by construction is documented as such. Example: an autonomous agent run has exactly one prompt heartbeat per launch, so `prompt_count == 1` separates it trivially. It stays in the table with a warning in its definition, and the detector author decides.

## 11. Unverified items and parked work

Each item names what settles it.

| Item | Settled by |
|---|---|
| Hackatime export `time` carries whole seconds only (inferred from Ruby's `iso8601` default) | a real export, T008 |
| WakaTime dump layout (`days[].heartbeats[]`), compression, and the `?` cells in section 3 | a real dump, T010 |
| `/api/v1/my/heartbeats` JSON shape, and that `total_seconds` equals R1 over the listing's window | a real listing, T011 and T022 |
| `HeartbeatExclusion.visibility_predicate` effect on totals | read in T015a from the vendored model (section 7.2): hidden rows are absent from the rows and from the totals the server produces, the export included. `user.heartbeats` is a plain `has_many` (`app/models/user.rb`, run 006), so the premise holds |
| `no_ai_coding` predicate in `stats_controller.rb` | settled in T016b for the `total_seconds` request (`category != 'ai coding'`, section 7.2). The `boundary_aware` request is a different function and the `WakatimeService` branch is not vendored, so what `no_ai_coding` does there is still open |
| Postgres `float8::integer` rounding and window semantics versus DuckDB | Postgres CI job, T062 |
| WakaTime server algorithm, including whether the boundary is `<` or `<=` | cannot be settled, only documented |
| ijson C backend wheel on Windows | settled in T007: wheel installs, `yajl2_c` active (Windows 10, CPython 3.12) |
| Dedupe by anti-join versus a primary key at 5 million rows | settled in T006 (anti-join) and T006b (time range), section 5 |
| `ai_session` equals the Claude `session_id` | T028 and T034 |
| Frontend toolchain compatibility (TypeScript 7, Vite 8, React 19, ECharts 6) | settled for TypeScript, Vite, React and Vitest in T048: all work except TypeScript 7 (`openapi-typescript` crashes on it), so 5.9.3 is pinned. ECharts 6.1.0 was checked in T050: it installs with no peer dependencies and draws the timeline (modular import, 548 kB as its own chunk, 185 kB gzipped) |
| Docs-site tool (mkdocs-material maintenance status) | T063 |
| DuckDB 2.0 storage format version: the guide says 69, this build wrote 999 for `latest` and `v2.0.0` | the DuckDB docs or a DuckDB maintainer. The rest of `storage_compatibility_version` is settled in section 5 (T004) |
| License for the package | the user. No LICENSE file is added until the user chooses. T061 lists this in the worklog as a question |

**Parked: reading the raw wakatime-cli offline queue (`offline_heartbeats.bdb`).** It is a bbolt file. No maintained Python reader was found, and the queue only holds heartbeats that have not been sent yet. `wakatime-cli --print-offline-heartbeats N` already prints it as JSON that the `wakatime-cli-json` reader accepts. If a raw reader is ever wanted: write a minimal read-only bbolt page parser and validate it against a `.bdb` taken from wakatime-cli's own test data, if such a file exists at the pinned tag (unchecked).

**Parked: Wakapi as a data source.** Wakapi has no user-facing export in the files read (not exhaustive), and its WakaTime-compatible heartbeat endpoint was not read. Wakapi is used here only as a second reference implementation for durations.

