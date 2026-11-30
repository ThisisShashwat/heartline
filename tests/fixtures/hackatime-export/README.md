# hackatime-export fixture

**Synthetic.** Every value is made up. No real export was used, none is committed (the standing
rule in docs/backlog.md).

The shape comes from `app/jobs/heartbeat_export_job.rb` in `hackclub/hackatime` at commit
`64955ee0023d0b95538f6d305b00cd0cd9188874`: `export_info` with `exported_at`, `date_range`,
`total_heartbeats` and `total_duration_seconds`, then `heartbeats` with the fields of
`HEARTBEAT_EXPORT_FIELDS` plus `time`, `created_at` and `updated_at` as ISO 8601 text.
`export.json` is pretty-printed here for reading. The real file is written on one line.

The first five rows are valid and cover a human editor row, an `ai coding` file row with the
`ai_*` fields, an `app` row with a prompt length, a row where nearly everything is null, and a
`domain` row with a 64-bit id. Rows 1006 to 1009 and the bare `42` are rejects: a time without a
UTC offset, an unknown key, an out-of-range integer and a boolean where a number belongs, a missing
time, and a row that is not an object. `export_info.total_heartbeats` says 10 because that is how
many rows are in the file, rejects included.

Cells that are `?` in architecture.md section 3, so not confirmed by a real export:
- `time` is whole seconds here (Ruby's `iso8601` default). A real export may differ.
- The offset on `time`. The job formats `Time.at(...)` in the server's local zone. The fixture
  uses `+00:00`, `Z` and `+05:30` to cover offsets, which does not say which one a server writes.
- `export_info.date_range` is `Date.iso8601`-style dates. `total_duration_seconds` is an integer
  here because `duration_seconds` ends in `::integer`.

(The first three cells were settled by the first real export, run 032: whole seconds, `+00:00` and
dates, integers. `export.json` keeps its mixed offsets on purpose: the reader accepts them.)

## real-shape.json (synthetic, added in run 032)

Also entirely made up, with the shape that the first real export showed (docs/formats.md and
docs/export-check.md, aggregates only): every row has the same 30 keys, `time` is whole
seconds with `+00:00`, `created_at` and `updated_at` end in `Z`, `line_additions` and
`line_deletions` are null, `dependencies` is always a list, `branch` can be an empty string, and
`source_type` can be `test_entry`. It has 9 rows, `export_info.total_heartbeats` says 9, and none
is a reject:
- 5001 to 5003: three Claude Code file rows of one second, equal in every field but `id`;
- 5010 and 5011: two prompt `app` rows of the next second, equal but for `id`;
- 5020 and 5021: two timelapse rows (category `timelapsing`, type `timelapse`, editor `lapse`),
  equal but for `id`;
- 5030: a `test_entry` row with no project, an empty editor and no user agent;
- 5031: a human editor row.

The pairs are what a real export holds for two heartbeats less than a second apart: the server
keeps both, the export cuts the time to the second, and only `id` tells them apart.
