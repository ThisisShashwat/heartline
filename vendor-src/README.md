# vendor-src

Verbatim upstream source, pinned, for workers to read and port from. Workers cannot fetch it themselves: `curl` is refused by the headless harness even when allowlisted (runs 002 to 004), and WebFetch only returns a paraphrase. The scheduler fetched these files on 2026-11-18 with `curl -sL` from raw.githubusercontent.com.

Do not edit anything here. To get another file, add it to the worklog under "Open requests for the scheduler", with repo, commit and path.

| Folder | Upstream | Pin | License |
|---|---|---|---|
| `hackatime/` | github.com/hackclub/hackatime | commit `64955ee0023d0b95538f6d305b00cd0cd9188874` | MIT (`hackatime/LICENSE`) |
| `wakapi/` | github.com/muety/wakapi | commit `5db74df7136c592c6bdaa9be3978bc6ec8d0e41d` | MIT (`wakapi/LICENSE`) |
| `wakatime-cli/` | github.com/wakatime/wakatime-cli | tag `v2.28.4` | BSD 3-Clause (`wakatime-cli/LICENSE`) |
| `claude-code-wakatime/` | github.com/wakatime/claude-code-wakatime | v4.1.0, copied from the local plugin cache | BSD 3-Clause (`claude-code-wakatime/LICENSE`) |

Checks: `hackatime/app/models/concerns/heartbeatable.rb` has git blob `d033bd276ea351d4552c67167c8cd8a636dff90d`, matching the `d033bd27` that architecture.md cites.

Files:
- hackatime: `app/models/concerns/heartbeatable.rb` (duration SQL, streaks), `app/models/heartbeat_exclusion.rb` (it is under `app/models/`, not `concerns/`), `app/models/heartbeat.rb`, `app/services/wakatime_user_agent_parser.rb`, `app/jobs/heartbeat_export_job.rb`
- hackatime, added for run 006: `app/controllers/api/v1/stats_controller.rb` (under `api/v1/`, not `app/controllers/`; the `no_ai_coding` scope), `app/models/user.rb`, `app/controllers/api/v1/my/heartbeats_controller.rb`
- wakapi: `services/duration.go` (`getLive`), plus `models/duration.go`, `models/shared.go` and `models/heartbeat.go` (added for run 006)
- wakatime-cli: `pkg/ai/claude.go`, `pkg/ai/ai.go`, `cmd/heartbeat/ai_sync.go`, plus, added for run 007: `cmd/heartbeat/heartbeat.go`, `pkg/heartbeat/heartbeat.go`, `pkg/ai/checkpoints.go`, `pkg/ai/sync_lock.go`, `pkg/ai/transcript_clock.go`
- hackatime, added for run 007: `config/routes.rb`, `app/services/heartbeat_ingest.rb`
- added for run 008: wakatime-cli `pkg/ai/wsl.go`, `pkg/ai/wsl_stub.go`, `pkg/ai/wsl_windows.go`, `cmd/handler/handler.go`, `cmd/handler/option.go` (option.go only wires the preprocessors; if their bodies are elsewhere, request those packages by name), hackatime `app/controllers/api/hackatime/v1/hackatime_controller.rb`, `db/schema.rb`
- added for run 009: wakatime-cli `pkg/heartbeat/category.go`, `entity.go`, `entity_modify.go`, `format.go`, `sanitize.go`
- claude-code-wakatime: `src/*.ts`, `hooks/hooks.json`

All four licenses are permissive. When code is ported or quoted into heartline, keep the upstream copyright notice in the file header, as the license requires.
- added for run 033: wakapi `models/compat/wakatime/v1/data_dump.go`, `models/compat/wakatime/v1/json_export.go`, `routes/settings.go`, `routes/api/heartbeat.go`; wakatime-cli `pkg/windows/windows.go`, `windows_api_stub.go`, `windows_api_windows.go`. Note: `routes/settings.go` has no "export" handler at this commit. Wakapi's dump models appear to describe WakaTime's format for importing, not an export of Wakapi's own. Check this before building T092.
