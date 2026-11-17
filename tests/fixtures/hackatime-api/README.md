# hackatime-api fixture

**Synthetic.** Every value is made up, and `203.0.113.7` is a documentation address (RFC 5737). No
real API response was used, none is committed (the standing rule in docs/backlog.md).

The shape comes from `app/controllers/api/v1/my/heartbeats_controller.rb` and `db/schema.rb` in
`hackclub/hackatime` at commit `64955ee0023d0b95538f6d305b00cd0cd9188874`: `index` renders
`{start_time, end_time, total_seconds, heartbeats}` and serialises the relation with the default
`to_json`, so each row has every column of the `heartbeats` table, including `fields_hash`,
`user_id`, `ip_address`, `ja4_id`, `ysws_program` and `deleted_at`. `listing.json` is pretty-printed
here for reading.

Rows 2001 to 2004 are valid: a human editor row, an `ai coding` row, an `app` row with a prompt
length and `source_type` `wakapi_import`, and a row where nearly every column is absent. Rows 2005
to 2007 and the bare `null` are rejects: a row the server deleted (`deleted_at` set), a key that is
not a column, an integer `source_type`, and a row that is not an object. `total_seconds` is 90
because it is made up, it is not computed from the rows (T022 does that comparison).

Cells that are `?` in architecture.md section 3, so not confirmed by a real response:
- `source_type` is the enum's name as a string (`direct_entry`, `wakapi_import`, `test_entry`) here.
  `schema.rb` says the column is an integer, and the names come from the model's enum, which
  `as_json` should use. If a real listing prints the integer, every row is rejected and says why.
- `time` is a float with a fraction. `created_at` and `updated_at` are ISO 8601 with milliseconds
  and a `Z`, as Rails writes a datetime.
- `start_time` and `end_time` are ISO 8601 with milliseconds and the offset of the request.
  `total_seconds` is an integer (`duration_seconds` ends in `::integer`).
- That a listing never contains a row with `deleted_at` set. The controller reads
  `current_user.heartbeats`, and whether that association already hides deleted rows was not read.
