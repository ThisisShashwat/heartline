# Breakdowns

`heartline breakdown` splits the time an engine credits by project, language, category, editor, operating system or machine (`--by`, `project` when it is left out). A total made of gaps has no single split: a gap between two heartbeats of different projects belongs to neither project in any natural way. Two splits exist, they give different numbers on the same heartbeats, and the output always says which one it is. The engines are in [durations.md](durations.md), the design in [architecture.md](architecture.md) section 7.2.

## Two attributions

| `--attribution` | What a gap does | Rows add up to the total? | For Hackatime it is |
|---|---|---|---|
| `group` (default) | Gaps are measured between heartbeats of the same group. A gap that crosses groups is credited to nobody, and a gap inside a group can span another group's heartbeats. | Not in general: less when gaps cross groups, more when a group's gap spans another's heartbeats. | `duration_seconds` with a group (R2) |
| `owner` | Every gap of the ungrouped chain is credited once, to the heartbeat the engine gives it to. | Yes. | `attributed_durations_by`: each capped gap goes to the later heartbeat's value |

The second Hackatime computation is vendored from its source as `src/heartline/durations/reference/hackatime_attributed.sql` and a test runs it beside heartline's `owner` split on generated heartbeats, so the claim above is checked and not asserted. One difference is on purpose: Hackatime's query drops heartbeats that have no value (NULL or empty) from the result, and heartline shows them as a `(none)` row so no credited time disappears from view.

Which heartbeat is given a gap depends on the engine. Hackatime credits the later heartbeat of a pair. Wakapi extends the duration that is already running, which belongs to the earlier one, so the same gap lands on a different project (see the last example).

## An example

[examples/synthetic-projects.json](examples/synthetic-projects.json) has seven made-up heartbeats of two projects, `api` and `web`, in the `wakatime-cli-json` shape. Nothing in it is real data. Seconds after 09:00:00:

| 0 | 30 | 60 | 90 | 400 | 430 | 460 |
|---|---|---|---|---|---|---|
| api | api | web | web | api | web | api |

The gaps are 30, 30, 30, 310, 30 and 30 s. Hackatime caps the 310 s gap at 120 s, so it credits 30 + 30 + 30 + 120 + 30 + 30 = 270 s in all.

```text
$ heartline breakdown
hackatime (reference-sql), timeout 120 s, subject demo
credited time by project, attribution group
Gaps are measured inside each group, so the groups do not add up to the total.
┌─────────┬────────────┬────────────┬──────────┬───────┐
│ project │ heartbeats │ credited s │ server s │ share │
├─────────┼────────────┼────────────┼──────────┼───────┤
│ api     │ 4          │ 210.000    │ 210      │ 77.8% │
│ web     │ 3          │ 150.000    │ 150      │ 55.6% │
└─────────┴────────────┴────────────┴──────────┴───────┘
The rows add up to 360.000 s against 270.000 s ungrouped: 90.000 s more.
A group's gap can span the heartbeats of another group.
```

`api` has heartbeats at 0, 30, 400 and 460 s: gaps of 30, 370 (capped to 120) and 60, so 210 s. `web` has 60, 90 and 430 s: 30 and 340 (capped to 120), so 150 s. The 370 s gap of `api` spans all of `web`'s first stint, and the 340 s gap of `web` spans `api`'s heartbeat at 400 s, so each project is credited a capped gap that the ungrouped chain credits once. The rows add up to 90 s more than the total, and the share column is of the ungrouped total, so it does not add up to 100%.

```text
$ heartline breakdown --by project --attribution owner
hackatime (reference-sql), timeout 120 s, subject demo
credited time by project, attribution owner
Each gap goes to the heartbeat the engine gives it to, so the rows add up to the total.
heartbeats is how many heartbeats carry the value.
┌─────────┬────────────┬────────────┬──────────┬───────┐
│ project │ heartbeats │ credited s │ server s │ share │
├─────────┼────────────┼────────────┼──────────┼───────┤
│ api     │ 4          │ 180.000    │ 180      │ 66.7% │
│ web     │ 3          │ 90.000     │ 90       │ 33.3% │
└─────────┴────────────┴────────────┴──────────┴───────┘
The rows add up to the total, 270.000 s.
```

Each gap goes to the heartbeat that ends it. `api` gets the gap into its heartbeat at 30 s (30), at 400 s (the 310 s gap, capped to 120) and at 460 s (30): 180 s. `web` gets the gaps into its heartbeats at 60, 90 and 430 s (30 each): 90 s. Together 270 s.

The same split under Wakapi, which credits the gap to the heartbeat before it and has a 600 s timeout:

```text
$ heartline breakdown --by project --attribution owner --engine wakapi
wakapi (reference-code), timeout 600 s, subject demo
credited time by project, attribution owner
Each gap goes to the heartbeat the engine gives it to, so the rows add up to the total.
heartbeats is how many heartbeats carry the value.
┌─────────┬────────────┬────────────┬──────────┬───────┐
│ project │ heartbeats │ credited s │ server s │ share │
├─────────┼────────────┼────────────┼──────────┼───────┤
│ web     │ 3          │ 370.000    │ 370      │ 80.4% │
│ api     │ 4          │ 90.000     │ 90       │ 19.6% │
└─────────┴────────────┴────────────┴──────────┴───────┘
The rows add up to the total, 460.000 s.
```

The 310 s gap (90 to 400 s) is now `web`'s, because the heartbeat at 90 s is `web`, and it is credited in full, because 310 s is below 600 s. So `web` is credited 30 + 310 + 30 = 370 s and `api` 30 + 30 + 30 = 90 s. The same project is the larger of the two under one engine's split and the smaller under another's. A breakdown is only meaningful with its engine and attribution named, which is why both are printed.

## Options

| Option | Meaning |
|---|---|
| `--by COLUMN` | Required: `project`, `language`, `category`, `editor`, `operating_system` or `machine`. |
| `--attribution group\|owner` | The split, above. `group` by default. |
| `--engine NAME` | `hackatime` by default, or `wakatime` or `wakapi`. |
| `--timeout SECONDS` | The engine's own when left out. |
| `--scope`, `--since`, `--until`, `--tz` | As for `durations`. |
| `--limit N` | Rows in the table, most credited first. `--json` is not limited. |
| `--json` | Every row, with the total, what the rows add up to and what the split lost. |

## What it does not show

- **`server s` is each row's own whole number.** The server casts each group's sum to an integer separately, so the integer rows need not add up to the integer total.
- **`heartbeats` under `group` is what the engine reports for the group.** For Hackatime and WakaTime that is the heartbeats with the value. Wakapi labels each gap with the value of the heartbeat it credits, so a group is the credit rows it owns and a heartbeat that is never credited (the last of a run) is not counted under its own value. Under `owner` it is always the heartbeats that carry the value.
- **A column the source never sends is one `(none)` row.** Editor, operating system and machine come from the source: a Hackatime export has them, a `wakatime-cli` file has them only where the user agent parses ([formats.md](formats.md)).
