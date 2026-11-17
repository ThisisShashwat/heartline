# Input formats

One section per format, written by the item that implements its reader: T008 `hackatime-export`,
T009 `wakatime-cli-json`, T010 `wakatime-dump`, T011 `hackatime-api`. Each section has the same
parts: container, layout, field mapping, rejects, quirks, and what is unverified. The canonical
columns and the full source-mapping table are in [architecture.md](architecture.md) section 3.

Every reader is a function from a binary stream to an iterator of `Heartbeat | Rejected`
(`heartline.ingest.rows`). A row that cannot become a heartbeat is never an exception: it comes out
as a `Rejected` with its position in the array, the reason and the row as the source had it, and
the runner (T012) stores it in `rejects`. The reason lists every bad field, not only the first.

A file is opened by `heartline.ingest.container.open_dump`, which looks at the first bytes and not
at the file name: `PK` is a zip, `1f 8b` is gzip, anything else is plain JSON. A zip must hold exactly
one `.json` file (folders and macOS `__MACOSX/` litter are not counted), otherwise `ContainerError`
says what it holds.

## hackatime-export

The file Hackatime emails after `POST /my/heartbeats/export`. Reader:
`heartline.ingest.formats.hackatime_export`. Fixture: `tests/fixtures/hackatime-export/`.

**Container.** A zip with one JSON file, named `heartbeats_<slack_uid or user_N>_<start>_<end>.json`
by the job (any name is accepted here). Plain and gzipped JSON also open.

**Layout.** One object, `export_info` first:

```json
{"export_info": {"exported_at": "...", "date_range": {"start_date": "...", "end_date": "..."},
                 "total_heartbeats": 0, "total_duration_seconds": 0},
 "heartbeats": [ {...}, {...} ]}
```

Rows are streamed from `heartbeats.item`. `export_info` is not stored yet: `total_heartbeats` is a
cross-check on the number of rows read, and `total_duration_seconds` is the server's own total for
the window, so it could verify the duration engines the way a `hackatime-api` listing does (see the
note under T012 in the backlog).

**Rows.** The 27 fields of `HEARTBEAT_EXPORT_FIELDS` plus `time`, `created_at` and `updated_at`:

| Export key | Canonical column |
|---|---|
| `id` | `source_row_id` (as text) |
| `source_type` | `origin` (`direct_entry`, `wakapi_import`, `test_entry`) |
| `time`, `created_at` | `time`, `created_at`: ISO 8601 text with a UTC offset, converted to epoch seconds |
| `updated_at` | dropped: it says when the server last touched the row, not when the work happened |
| every other key | the same name |

`project_root_count` and `ai_cached_input_tokens` are not in the export, so they are NULL. A null in
the file stays NULL: nothing is defaulted (Hackatime's ingest would default a missing `category`,
this reader does not).

**Rejects.** A row is rejected, and the import goes on, when:
- it is not a JSON object;
- it has a key outside the list above, which is named in the reason (this also catches a column the
  server adds later, and our own canonical names such as `source_row_id`, so a file is never read
  with a key silently ignored);
- any field fails the model: a missing or null `time`, a time without a UTC offset or outside
  `[1e9, 2e9)` seconds (architecture.md section 3, rule 2), a number outside the integer range, a
  boolean where a number belongs. The reason lists every bad field.

**Quirks.**
- The export carries whole seconds (Ruby's `iso8601` has no fraction by default), where the API
  listing and wakatime-cli carry fractions. The same heartbeat therefore gets a different dedupe key
  through each format, which is why `heartline import` refuses an overlapping import from a
  different format without `--allow-overlap` (architecture.md section 3, rule 6).
- Hackatime's own import (`HeartbeatImportService`) forces `source_type = wakapi_import` on every row
  it reads, so rows that were imported into Hackatime show `wakapi_import` in `origin` when exported.
- A zip made by macOS Finder carries `__MACOSX/._export.json` beside the real file. It is ignored.

**Unverified.** All of this section comes from reading `app/jobs/heartbeat_export_job.rb` at Hackatime
commit `64955ee0` (2026-11-17), none of it from a real export:
- that `time` has no fractional part, and which UTC offset the server writes (the job formats
  `Time.at(...)` in the server's local zone, so `+00:00`, `Z` or another offset);
- the value types in `export_info`, and that `HEARTBEAT_EXPORT_FIELDS` is still the same 27 names;
- the macOS-zip handling (it is a known Finder behaviour, not something seen in an export).

The first real export settles these (see Parked in the backlog).

## wakatime-cli-json

Heartbeats as wakatime-cli writes them. Reader: `heartline.ingest.formats.wakatime_cli`.
Fixture: `tests/fixtures/wakatime-cli-json/`.

**Container.** Plain JSON, or the same inside gzip or a zip. The usual source is the output of
`wakatime-cli --print-offline-heartbeats N`, which prints the unsent queue without deleting it.
The `--extra-heartbeats` stdin array and the body of a `heartbeats.bulk` request have the same
shape, because wakatime-cli builds all three from one struct.

**Layout.** A top-level array, one JSON object per heartbeat, read from prefix `item`. An object at
the top level gives no rows (format detection in T012 keeps such a file from being read as this
format).

**Rows.** The JSON of `heartbeat.Heartbeat` (`pkg/heartbeat/heartbeat.go`, wakatime-cli v2.28.4):
`branch`, `category`, `cursorpos`, `dependencies`, `entity`, `type`, `is_write`, `language`,
`lineno`, `lines`, `project`, `project_root_count`, `time`, `user_agent` and the AI fields
`ai_cached_input_tokens`, `ai_input_tokens`, `ai_line_changes`, `ai_output_tokens`,
`ai_prompt_length`, `ai_session`, `ai_subscription_plan`, `human_line_changes`. Every name is the
canonical column name. `time` is a float, so fractions are kept.

Fields tagged `omitempty` are left out when empty, and a missing key is NULL here: the reader never
fills a default. A zero that was sent (a pointer to 0, such as `ai_line_changes`) is kept as 0. A
zero that the struct drops (`ai_input_tokens` of 0) is simply absent, which this reader cannot tell
from "not measured". An empty `user_agent` becomes NULL.

Not in the JSON, so NULL: `source_row_id` (the offline queue's key is not in the value), `created_at`,
`origin`, `machine` (the CLI sends it as a header), `line_additions`, `line_deletions`. And `editor`,
`operating_system` and `ai_model`, which Hackatime derives from `user_agent`. **Those three are NULL
until T009a ports that parser.**

**Rejects.** As for `hackatime-export`: an element that is not an object, a key outside the list
above (named in the reason, so an `editor` or `machine` key from some other tool is not read), and
any model failure with every bad field listed (a missing `time`, a time string without a UTC
offset, an integer out of range, a string where a list belongs).

**Quirks.** Times are floats with sub-second precision, where the export has whole seconds, so the
same heartbeat read from both has different dedupe keys (architecture.md section 3, rule 6).

**Unverified.** The struct is read from source. Not seen: a real `--print-offline-heartbeats`
output (that it is exactly this array with no wrapper), a real bulk body, and whether any wakatime-cli
version before or after v2.28.4 adds keys, which would reject rows until the list is updated.

## wakatime-dump

The heartbeat data dump from `POST /users/current/data_dumps` with `{"type": "heartbeats"}`. Reader:
`heartline.ingest.formats.wakatime_dump`. Fixture: `tests/fixtures/wakatime-dump/`.

**Container.** Plain or gzipped JSON (a zip opens too). The download URL is on WakaTime's S3 bucket.

**Layout, unverified.** WakaTime's docs say only that a dump is JSON and, for the `daily` type, that
it holds summaries. They do not describe the `heartbeats` file. The layout read here is the one Wakapi's
importer parses: `{"range": {"start", "end"}, "days": [{"date", "heartbeats": [...]}]}`, rows from
`days.item.heartbeats.item`, numbered across days from 0.

**Rows.** The fields of the documented `GET /users/current/heartbeats` example (`entity`, `type`,
`category`, `time`, `project`, `project_root_count`, `branch`, `language`, `dependencies`,
`machine_name_id`, `ai_line_changes`, `human_line_changes`, `ai_session`, `ai_input_tokens`,
`ai_output_tokens`, `ai_prompt_length`, `ai_subscription_plan`, `lines`, `lineno`, `cursorpos`,
`is_write`), plus `id`, `created_at` and `user_agent_id`, plus `line_additions`, `line_deletions`,
`ai_cached_input_tokens` and `ai_model`, which architecture.md section 3 expects in a dump.

| Dump key | Canonical column |
|---|---|
| `id` | `source_row_id` |
| `machine_name_id` | `machine`, the opaque id kept as it is |
| `user_agent_id` | not stored: looked up, see below |
| `dependencies` | a list. The docs show a comma-separated string, so a string is split on commas and each name trimmed (an empty one gives NULL). A JSON list is kept as it is |
| `time` | float epoch seconds (kept as a fraction) |
| `created_at` | ISO 8601 text with an offset, converted to epoch seconds |
| every other key | the same name |

**The user-agents lookup.** The dump carries `user_agent_id` and not the user agent, so `user_agent`,
`editor` and `operating_system` are NULL unless the user supplies the saved response of
`GET /users/current/user_agents` (T012 and T013 expose it as `--user-agents FILE`).
`load_user_agents(path)` reads it, keyed by `id`: `value` becomes `user_agent`, `editor` becomes
`editor`, `os` becomes `operating_system`, all as WakaTime wrote them (no normalisation). An id
that is not in the file, or a row without one, gives NULL and is not an error. Accepted shapes: `{"data": [...]}`,
a bare list, and the single object the docs show under `data`. `ai_model`, `ai_model_version` and
`ai_model_complexity` are in the docs' user-agent item but are not used: `ai_model` comes from the row
when it has one.

**Rejects.** As for the other formats: a row that is not an object, a key outside the list above
(named in the reason, including an `editor` or `user_agent` key written directly into a row), and
any model failure with every bad field listed. A file that is not a user-agents response raises
`UserAgentFileError` before any row is read.

**Unverified.** The whole file layout (above), the key list of a row (a key not listed rejects the row, so
a real dump may need the list extended), whether `time` is a float and `created_at` ISO text (architecture.md
marks both from Wakapi's structs), whether `dependencies` is a string or a list in a dump, whether `data` of
the user-agents response is a list or a single object (the docs show an object), whether that response
is paginated, and whether `os` and `editor` there are the values a user agent string implies. The first real
dump settles these.

