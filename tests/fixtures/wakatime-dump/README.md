# wakatime-dump fixture

**Synthetic.** Every value is made up. No real WakaTime data dump or user-agents response was used,
none is committed (the standing rule in docs/backlog.md).

`dump.json` has the layout Wakapi's importer parses, `{"range": ..., "days": [{"date": ...,
"heartbeats": [...]}]}`. WakaTime's docs do not describe the file, so **the layout is unverified**.
Row keys are the fields of the documented `GET /users/current/heartbeats` example plus `id`,
`created_at` and `user_agent_id`. `dependencies` is a comma-separated string in that example, so the
first row uses one, and one row uses a list to cover the other shape.

`user-agents.json` has the fields of the documented `GET /users/current/user_agents` item (`id`,
`value`, `editor`, `ai_model`, `version`, `os`, `last_seen_at`, `is_browser_extension`,
`is_desktop_app`, `created_at`) under `data`. The docs show `data` as one object, this fixture
uses a list. `ua-3` is not used by any row.

Rows `hb-0001` to `hb-0004` are valid. `hb-0003` has an agent id that is not in the file, `hb-0004`
has no agent id at all. `hb-0005` to `hb-0009` are rejects: a time without a UTC offset, a key the
reader does not know, a boolean `lineno` together with a number where a list belongs, a missing
time, and a row that is a bare string.
