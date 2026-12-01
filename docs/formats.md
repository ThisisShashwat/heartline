# Input formats

One section per format, written by the item that implements its reader: T008 `hackatime-export`,
T009 `wakatime-cli-json`, T010 `wakatime-dump`, T011 `hackatime-api`. Each section has the same
parts: container, layout, field mapping, rejects, quirks, and what is unverified. The canonical
columns and the full source-mapping table are in [architecture.md](architecture.md) section 3.

Every reader is a function from a binary stream to an iterator of `Heartbeat | Rejected`
(`heartline.ingest.rows`). A row that cannot become a heartbeat is never an exception: it comes out
as a `Rejected` with its position in the array, the reason and the row as the source had it, and
the runner (T012) stores it in `rejects`. The reason lists every bad field, not only the first.

The format is detected by `heartline.ingest.detect.detect_format` from the first top-level keys: a top-level array is `wakatime-cli-json` (or `heartline-export` when its first row has a `source_format` key, and a Parquet file is `heartline-export` by its first bytes), the key `export_info` is `hackatime-export`, the key `days` is `wakatime-dump`, and the keys `total_seconds` and `heartbeats` together are `hackatime-api`. It stops reading as soon as the format is known, so a large file is not read to the end, and returns None for anything else (`--format` overrides it). Because the rule is the first match, an export that also had `total_seconds` would still be an export.

`heartline.ingest.runner.import_file` ties it together: it opens the file, detects or takes the format,
checks for a cross-format overlap, streams the rows through the reader in batches of 50,000, inserts them,
stores the rejects, and writes one `imports` row in which every row read is inserted, a duplicate or
rejected. `imports.meta` holds what the file said about itself (`start_time`, `end_time` and `total_seconds`
of a `hackatime-api` listing, the `export_info` of an export), an `overlap` entry when `allow_overlap`
let one through, and an `error` entry when the file failed part-way. A file that fails part-way (truncated
JSON, a bad gzip) keeps the batches that were complete and the error is raised, so a repeat of the same
import is safe: duplicates are skipped. A warning (not an error) is reported when an export's
`total_heartbeats` differs from the rows read, and when a user-agents file is given for a format that
does not use one.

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

```text
{"export_info": {"exported_at": "...", "date_range": {"start_date": "...", "end_date": "..."},
                 "total_heartbeats": 0, "total_duration_seconds": 0},
 "heartbeats": [ {...}, {...} ]}
```

Rows are streamed from `heartbeats.item`. `export_info` is stored in `imports.meta` (T012):
`total_heartbeats` is checked against the number of rows read (a shortfall is a warning), and
`total_duration_seconds` is the server's own total over exactly the exported rows, which `heartline
verify` compares the engine with the way it does a `hackatime-api` listing (T022a). The rows' times
are whole seconds, so the comparison has a stated bound (docs/durations.md, "Checking an export").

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
- The export carries whole seconds (Ruby's `iso8601` has no fraction by default; seen in a real
  export), where the API listing and wakatime-cli carry fractions. The same heartbeat therefore gets
  a different dedupe key through each format, which is why `heartline import` refuses an overlapping import from a
  different format without `--allow-overlap` (architecture.md section 3, rule 6).
- Hackatime's own import (`HeartbeatImportService`) forces `source_type = wakapi_import` on every row
  it reads, so rows that were imported into Hackatime show `wakapi_import` in `origin` when exported.
- A zip made by macOS Finder carries `__MACOSX/._export.json` beside the real file. It is ignored.

<!-- internal:start -->
**Seen in a real export (run 032).** One export of one account, N rows from 2024-05-23 to 2026-11-30, 87 MB as JSON in a zip with one member. Aggregates only; docs/export-check.md has the numbers and what they mean.
- **It imports with zero rejects and no unknown key.** Every row has the same 30 keys: the 27 of `HEARTBEAT_EXPORT_FIELDS` and `time`, `created_at`, `updated_at`. `export_info` has `exported_at` (text, `...Z`), `date_range` (`start_date` and `end_date`, `YYYY-MM-DD`), `total_heartbeats` and `total_duration_seconds` (integers), and its `total_heartbeats` equals the rows read.
- **`time` is whole seconds with the offset `+00:00`** (`2026-11-17T19:47:26+00:00`, all N rows; not `Z`, not another zone). `created_at` and `updated_at` are `...Z`. So the premise of the old "unverified" note holds: no row has a fraction. What it costs is in the next list.
- **Two server rows of one second can be identical in every exported field but `id`.** 764 rows (0.70 percent), in 719 groups of 2 to 10 rows with consecutive ids, mostly timelapse and Claude Code heartbeats. They are two heartbeats on the server, whose `fields_hash` has the full time, and the first version of the dedupe key merged them. A row's `source_row_id` is now part of its key (decisions.md, architecture.md section 3 rule 5), and the import reads N and inserts N.
- **`source_type`** is `direct_entry` (109,780 rows) and `test_entry` (10 rows, category `coding`, no user agent and no editor, 9 of them with no project); no `wakapi_import` in this account.
- **JSON types.** `id` is an integer, `dependencies` a list on every row (empty or not), `is_write` a boolean or null (45 percent null), `line_additions` and `line_deletions` are null on every row (the server does not fill them), the other counts are integers or null, and text fields are strings or null (an empty string and a null both become NULL: `branch` is `""` on 7,324 rows and `project` on 88). `branch` and `machine` are null on the 38 percent of rows that have no project root.
- **User agents.** 109,780 rows have one: `wakatime/vX.Y.Z (os-core-platform) go... <products>` with 4 to 12 tokens, and 41,991 are `wakatime/lapse ...` (Hack Club's timelapse tool: category `timelapsing`, type `timelapse`, editor `lapse`, operating system `lapse`; the category and the type are not in the wakatime-cli vocabulary of `model/vocab.py`, and are stored as they come).
- **heartline's port of Hackatime's user agent parser** (`ingest/useragent.py`) gives the stored `operating_system` on every one of the 109,780 rows, and the stored `editor` and `ai_model` on all 34,569 rows created since 2026-08, including every Claude Code row. The 3.1 percent of rows where it disagrees (3,442 of the 75,211 rows created before August on `editor`, 2,945 on `ai_model`) were all created in June and July 2026, all `ai coding` rows of agents other than Claude Code (a model or agent name in front of an editor in the user agent's products), where the server stored the first product as the editor and no model: the server's parser was different then. That is an inference from the dates (the server's history is not vendored), not a reading. The import keeps the exported values.
<!-- internal:end -->

**Still unverified.** The macOS-zip handling (a known Finder behaviour, not seen in an export), `source_type = wakapi_import` (the account has no such row), and whether a later server adds a key.

## synthetic

The file `heartline synth` writes (docs/synthetic.md). Reader: `heartline.ingest.formats.synthetic`.
Tests: `tests/ingest/formats/test_synthetic_format.py`, `tests/synth/`.

**Container and layout.** Exactly a `hackatime-export`: plain JSON (the generator writes plain
text, and a zip or gzip of one opens like any other), `export_info` first, rows streamed from
`heartbeats.item` and parsed by the export's own parser, so a row fails here exactly as it does
there. What makes it this format is one key more in `export_info`, `synthetic`, an object with
a `note` saying the data is generated and may not be presented as real, the `generator`, the
`profile`, its `label`, the `seed`, the number of `days` and the `start_date`.

**Detection.** `ingest/detect.py` reads `export_info` to its end (a handful of keys) and answers
`synthetic` when the key is among them and `hackatime-export` otherwise. Only a key of
`export_info` itself counts, not a deeper one, and a file cut off inside `export_info` before the
key is `hackatime-export`. `--format hackatime-export` stores the same file under that name; its
`imports.meta` still holds the `export_info` with the note.

**Stored as** `source_format = 'synthetic'`, `origin = 'direct_entry'` and `source_row_id` the
row's `id`, with `imports.meta = {"export_info": {..., "synthetic": {...}}}`. The count in
`export_info.total_heartbeats` is checked against the rows read as for an export.

**Not verified, because there is no server:** `heartline verify` refuses the file. The header's
`total_duration_seconds` is Hackatime's rule applied by the generator, and
`tests/synth/test_generator.py` holds it to the engine's total on the stored rows.

## heartline-export

The `.json` or `.parquet` file `heartline privacy export` writes, raw or redacted (docs/privacy.md).
Reader: `heartline.ingest.formats.heartline_export`. Tests: `tests/ingest/formats/test_heartline_export.py`,
`tests/ingest/test_heartline_export_import.py` and the invariance properties in
`tests/privacy/test_invariance.py` (`TestThroughImport`). It exists so that whoever is sent a shared
export can analyse it with heartline.

**Container and layout.** A `.json` file is a top-level array of objects whose keys are heartline's
column names, streamed from `item` like `wakatime-cli-json`, and may be zipped or gzipped. A
`.parquet` file is a table with the same columns, read by DuckDB (batches of 10,000 rows) and not
streamed through `ijson`; it is not looked inside a zip. Both are `privacy export`'s own output,
so a NULL is a missing value.

**Detection.** A file that starts with the Parquet magic bytes `PAR1` is this format whatever its
name. A JSON array whose **first row has a `source_format` key** is this format (a wakatime-cli
heartbeat has no such key, so the two arrays cannot be confused); only the first row, and only its
own keys, are looked at, and a file cut off inside that row is read as `wakatime-cli-json`, as it
was before this format existed. `--format heartline-export` overrides the rule, and then every
row without a `source_format` is a reject that says so.

**Field mapping.** Every `heartbeats` column that has a field in `Heartbeat` is read as it is,
including `source_row_id` when a raw export has one. Four columns belong to the store and are
dropped: `seq`, `import_id`, `subject` (the importer's `--subject` decides who the rows are
for) and `dedupe_key` (computed again). **`source_format` is kept: a row stays what it was read
from** (`hackatime-export`, `synthetic`, ...), because the flags and the features look at the source
(`whole_second_times` asks whether a source writes fractions) and an export of Hackatime rows
must behave like them. Only the import is `heartline-export` (`imports.source_format`).

**Rejects.** A row that is not an object, has no `source_format`, has a column that is not a
heartbeat column (by name, as in every format) or fails the model is a reject with the reason. A
Parquet file with no `time` or no `source_format` column, or one DuckDB cannot read, is an error
(`ExportFileError`, one `error:` line from the commands), recorded in `imports.meta.error`. A value a
heartbeat cannot hold, such as a TIMESTAMP in a column that should be epoch seconds, becomes its text
and is rejected with the model's reason.

**Overlap.** The check for rows that another import of the subject already holds compares the kind of
import and not the `source_format` of the rows, so importing the same export twice is not an
overlap (the second inserts nothing), while importing the export of rows that a `hackatime-export`
import of the same subject already holds is, as for any other pair of formats.

**Beside the file.** `out.parquet.report.json`, when it is there, is kept in `imports.meta` as
`export_report` (heartline version, `redacted`, `kind`, `format`, `rows`, the subject as it was written,
`salt_id`, `options`), without its per-column detail. A file whose report says `kind: "features"`
(a feature export) is refused before anything is stored, a report that cannot be read is noted in
`imports.meta.export_report_error` and does not stop the import, and a report whose `rows` differs
from the rows read is a warning.

**Verified.** The times of a Parquet and of a JSON file come back to the last bit (a property over
floats, and a test with times that have no short binary form). Credits under all three engines, the
sessions and the 41 features of a redacted export read back through `heartline import` equal those
of the stored data (`TestThroughImport`), and with a shift of whole weeks equal them but for the two
absolute times.

**Not verified.** The files of `privacy export` are all the format has: a Parquet or JSON file from
another tool with these column names would be read, and nothing says it is what it claims.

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
`origin`, `machine` (the CLI sends it as a header), `line_additions`, `line_deletions`.

**Derived from `user_agent`.** `editor`, `operating_system` and `ai_model` are not in the JSON.
Hackatime derives them from `user_agent` with `WakatimeUserAgentParser`, and this reader runs a port
of that parser (`heartline.ingest.useragent`, from `app/services/wakatime_user_agent_parser.rb` at
commit `64955ee0`). The three are never read from a key of the same name: a row with an `editor`
key is still rejected as an unknown field. What the parser does with a wakatime-cli agent such as
`wakatime/v2.28.4 (windows-10.0.19045-amd64) go1.25.0 vscode/1.100.0 vscode-wakatime/25.0.0`:
- `operating_system` is the platform in parentheses, made a name (`windows`, `macos`, `linux`,
  `wsl` for a `-wsl2-` kernel, `android`, `chromeos`, `ios`), or "" for platforms that are not an OS.
- `editor` is the first product of the chain after the runtime (`go1.25.0`, `node/20`, `python3`
  are skipped) that is not plumbing, and a plugin such as `vscode-wakatime` names its own editor
  (a fork such as `cursor` that reports the VS Code plugin keeps its own name). A few names are
  merged (`claude` and `claudecode` become `claude-code`, `idea` becomes `intellijidea`).
- `ai_model` is only taken when the row's `category` is `ai coding`, in any letter case. It is the
  model token that the AI transcript parser puts first in the chain (`opus/4-5` in `... go1.25.0
  opus/4-5 claude-code/2.1.5 claude-code-wakatime/4.1.0`), which is then not the editor, or a model
  carried as the version of a `copilot` or `gemini` token. The same text under another category
  gives no model and the model token becomes the editor, as upstream does.
- A user agent that does not parse (upstream's `err`) leaves all three NULL. Upstream's caller is
  not vendored, so how it uses a partial result (an OS with no editor) is not known, and a NULL is
  never wrong.
- The wakatime-cli format only. The Hackatime export and listing carry the three columns already,
  so they are not derived there, and the WakaTime dump gets editor and OS from the user-agents file
  or not at all.

The port covers the whole upstream file (browser, Onshape and the legacy formats too). It was
checked against cases traced by hand from the Ruby and by a fuzz test that it never raises
(`tests/ingest/test_useragent.py`), not against upstream's own regression tests, which are not
vendored. ASCII only: Ruby's `/i` folds a few non-ASCII letters that this port does not.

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

**What the Wakapi source shows (T092, run 033).** The files of Wakapi at the pinned commit are in `vendor-src/wakapi/` and say this, read from their text and not from a summary:

- `models/compat/wakatime/v1/json_export.go` is the structure Wakapi parses for a WakaTime JSON export: `range` with integer `start` and `end`, and `days`, a list of objects with a text `date` and `heartbeats`. That is the layout above, now confirmed from the Go struct (the type of one heartbeat there, `HeartbeatEntry`, is not among the files, so the keys of a row are still not shown by this source).
- `models/compat/wakatime/v1/data_dump.go` is the answer of WakaTime's data dump status request (`id`, `type`, `download_url`, `status`, `percent_complete`, `expires`, `created_at`, `has_failed`, `is_stuck`, `is_processing`, in a list with `total` and `total_pages`): the way a dump's `download_url` is found. Nothing in heartline reads it; the file is downloaded by its user.
- Wakapi has no export of its own at this commit. `routes/api/heartbeat.go` registers `POST` routes only (`/heartbeat`, `/heartbeats`, `/users/{user}/heartbeats` and `.bulk`, and the `/v1` and `/compat/wakatime/v1` forms of them), and `routes/settings.go` has an `import_wakatime` action and none that exports. So there is no Wakapi file to read, and a Wakapi user's heartbeats reach heartline as the WakaTime dump above or as what their wakatime-cli sent (`wakatime-cli-json`).
- What `POST ... heartbeats.bulk` accepts is the JSON of `models.Heartbeat`, whose tags include `editor`, `ai_model`, `operating_system`, `machine`, `created_at`, `line_additions` and `line_deletions` beside the keys of wakatime-cli. A file of heartbeats serialised by Wakapi's model would therefore have keys the `wakatime-cli-json` reader rejects, but no Wakapi route returns such a file.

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

## hackatime-api

The response of `GET /api/v1/my/heartbeats?start_time=...&end_time=...`, saved with `curl` (heartline
never calls the API). Reader: `heartline.ingest.formats.hackatime_api`. Fixture:
`tests/fixtures/hackatime-api/`.

**Container.** Plain or gzipped JSON (a zip opens too).

**Layout.** One object, written in this order by Rails: `start_time`, `end_time`, `total_seconds`, then
`heartbeats`, an array. Rows are read from `heartbeats.item`. The controller selects
`current_user.heartbeats` with `time >= start_time AND time <= end_time`, ordered by `time`, with no
pagination and no limit (read from `heartbeats_controller.rb`).

**Header.** `read_header(stream)` returns the values of `start_time`, `end_time` and `total_seconds`
that precede the rows, without reading the rows, as a dict for `imports.meta` (T012 stores it, and
calls `open_dump` a second time for the rows). `total_seconds` is the server's own `duration_seconds`
for the window, an integer, so it is the oracle `heartline verify` compares the duration engines
with (T022). A header key written after the rows is reported missing and not read.

**Rows.** Rails' default `to_json` of a `Heartbeat`, so every column of the table: `id`, the `ai_*`
columns (not `ai_cached_input_tokens`), `branch`, `category`, `created_at`, `cursorpos`,
`dependencies` (a list), `editor`, `entity`, `is_write`, `language`, `line_additions`,
`line_deletions`, `lineno`, `lines`, `machine`, `operating_system`, `project`, `project_root_count`,
`source_type`, `time` (a float), `type`, `user_agent`, `human_line_changes`, and the ones below.

| Listing key | Canonical column |
|---|---|
| `id` | `source_row_id` |
| `source_type` | `origin` (the enum's name as text, see unverified) |
| `time`, `created_at` | `time` as a float, `created_at` as epoch seconds from ISO 8601 with milliseconds |
| `fields_hash`, `user_id`, `updated_at` | dropped: the server's dedupe hash, the account id and a modification time |
| `ip_address` | **dropped, never stored**: it is personal data. It is also removed from the raw copy of a rejected row |
| `ja4_id`, `ysws_program` | dropped: a TLS fingerprint reference and a Hack Club program attribution, not canonical columns |
| `deleted_at` | a row with it set is **rejected** ("deleted on the server at ..."): the server no longer counts it |
| every other key | the same name |

**Rejects.** A row that is not an object, a server-deleted row, a key that is not a column of the
table (named in the reason, so a column Hackatime adds later is not silently dropped), and any model
failure with every bad field listed.

**Quirks.** The listing has fractional `time`, so the same heartbeat read from the whole-second
export has a different dedupe key (architecture.md section 3, rule 6). A listing is bounded by the
window the user asked for, so a `total_seconds` comparison only holds for a window that starts and ends
where the heartbeats do (T022).

**Unverified.** All of it comes from `heartbeats_controller.rb`, `heartbeat.rb`, `user.rb` and
`db/schema.rb` at `64955ee0`, none from a captured response. Read in run 006: the controller selects
`time >= start AND time <= end` from `current_user.heartbeats` (a plain `has_many`) in time order and
renders `total_seconds` from that relation.
- `source_type` is a string. `schema.rb` says the column is an integer, and `as_json` of a Rails enum
  gives the name, which the model is believed to declare. If a listing shows an integer, every row is
  rejected with `origin: Input should be a valid string`.
- The exact form of `start_time` and `end_time` (the parsed `Time` through `as_json`), and that
  `total_seconds` is an integer.
- That the deleted-row reject ever fires: `current_user.heartbeats` carries `Heartbeat`'s default
  scope `where(deleted_at: nil)` (`heartbeat.rb`), so a soft-deleted row should never be listed.
  The reject stays as a guard.
- That there is no row limit in practice (a reverse proxy may impose one).

