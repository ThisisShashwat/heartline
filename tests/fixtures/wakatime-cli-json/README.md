# wakatime-cli-json fixture

**Synthetic.** Every value is made up. No real offline queue or `--extra-heartbeats` payload was
used, none is committed (the standing rule in docs/backlog.md).

The shape comes from the `Heartbeat` struct in `pkg/heartbeat/heartbeat.go` of
`wakatime/wakatime-cli` at tag `v2.28.4`: a top-level array, one JSON object per heartbeat, with
the tags that are not `"-"`, and `omitempty` fields absent when empty. `heartbeats.json` is
pretty-printed here for reading.

The first five rows are valid: a human editor row with `project_root_count` and dependencies, an
`ai coding` file row with every `ai_*` field including `ai_cached_input_tokens`, an `app` row with a
prompt length, a minimal row with an empty user agent, and a row with `human_line_changes` and an
explicit `ai_line_changes` of 0. The last five are rejects: a time with no UTC offset, a key the
struct does not have (`editor`), an out-of-range `lineno` together with a string where a list
belongs, a missing time, and an element that is an array and not an object.

Cells that are `?` in architecture.md section 3 or not settled by the struct alone:
- Whether `--print-offline-heartbeats` prints exactly this array, with these keys and no wrapper.
  It was read from `cmd/offlineprint/offlineprint.go` in run 001, not run against a real queue.
- Whether the bulk request body and the `--extra-heartbeats` array are the same shape. They are
  built from the same struct, which this fixture assumes.
- The editor, operating system and AI model are not in the JSON. They are parsed from
  `user_agent` by a port of Hackatime's parser (T009a), so the golden has `vscode` on `windows` and
  `macos` and `claude-code` on `linux`, and no `ai_model`: the two `ai coding` rows carry no model
  token, only the client and its plugin. The values are what the Ruby gives for these strings, traced
  by hand, not what a server stored.
