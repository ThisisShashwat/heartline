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
