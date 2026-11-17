# Duration engines

An engine turns heartbeats into credited time. heartline has more than one because the tools that pay or report hours disagree, and the disagreement is mostly a difference in rule, not in data. This page explains the rules and shows, on one synthetic day, where two engines part ways. The design is in [architecture.md](architecture.md) section 7.

## What an engine does

An engine looks at one subject's heartbeats in time order and gives each one a credit: the seconds its gap to the previous heartbeat earns. The first heartbeat has no gap and earns nothing. Totals, per-project numbers and comparisons are sums over that credit table.

| Engine | A gap earns | Default timeout | How far to trust it |
|---|---|---|---|
| `hackatime` | the lesser of the gap and the timeout, so a long gap still earns the timeout | 120 s | `documented`: written from Hackatime's rule, not yet compared with its query (backlog T014a) |
| `wakatime` | the whole gap when it is within the timeout, and nothing when it is longer | 900 s | `documented`: follows WakaTime's documentation, which cannot be checked against the closed server |

Three labels exist. `reference-sql` means the engine runs a query copied from the upstream code, `reference-code` a port checked against upstream code by hand, and `documented` a reading of documentation or of the rule only. `heartline durations` prints the label next to every number, so the trust level is never out of sight.

Every total comes in two forms. The float sum is exact to the heartbeats' own precision. The server style total is the whole number a server reports, and it rounds halves to the even neighbour (a total of 2.5 s is shown as 2, and 3.5 s as 4), which is what a Postgres cast of a float does and what DuckDB's cast of a DOUBLE does.

## A synthetic day, two engines

[examples/synthetic-day.json](examples/synthetic-day.json) holds 11 made-up heartbeats in the `wakatime-cli-json` shape. Nothing in it is real data.

| Time (UTC) | Gap | `hackatime` credits (timeout 120 s) | `wakatime` credits (timeout 900 s) |
|---|---|---|---|
| 09:00:00 | first | 0 | 0 |
| 09:00:30 | 30 s | 30 | 30 |
| 09:01:00 | 30 s | 30 | 30 |
| 09:01:30 | 30 s | 30 | 30 |
| 09:06:30 | 300 s | 120 | 300 |
| 09:07:00 | 30 s | 30 | 30 |
| 09:27:00 | 1,200 s | 120 | 0 |
| 09:37:00 | 600 s | 120 | 600 |
| 09:47:00 | 600 s | 120 | 600 |
| 12:47:00 | 10,800 s | 120 | 0 |
| 12:47:30 | 30 s | 30 | 30 |
| Total | | 750 | 1,650 |

Import it and compare the two engines. Each engine uses its own default timeout:

```text
$ heartline durations compare hackatime wakatime
hackatime (documented, timeout 120 s) against wakatime (documented, timeout 900 s), subject demo
┌───────────┬────────────┬──────────┐
│ engine    │ credited s │ server s │
├───────────┼────────────┼──────────┤
│ hackatime │ 750.000    │ 750      │
│ wakatime  │ 1650.000   │ 1650     │
└───────────┴────────────┴──────────┘
┌───────────┬──────────┬────────────┬─────────────┬────────────┬──────────────┬─────────────────────────────────────────────────┐
│ hackatime │ wakatime │ heartbeats │ hackatime s │ wakatime s │ difference s │ what happened                                   │
├───────────┼──────────┼────────────┼─────────────┼────────────┼──────────────┼─────────────────────────────────────────────────┤
│ capped    │ joined   │ 3          │ 360.000     │ 1500.000   │ +1140.000    │ hackatime credited the timeout instead of the   │
│           │          │            │             │            │              │ longer gap, wakatime credited the whole gap     │
│ capped    │ dropped  │ 2          │ 240.000     │ 0.000      │ -240.000     │ hackatime credited the timeout instead of the   │
│           │          │            │             │            │              │ longer gap, wakatime credited nothing for the   │
│           │          │            │             │            │              │ long gap                                        │
│ joined    │ joined   │ 5          │ 150.000     │ 150.000    │ +0.000       │ both credited the whole gap                     │
│ first     │ first    │ 1          │ 0.000       │ 0.000      │ +0.000       │ both started a chain                            │
└───────────┴──────────┴────────────┴─────────────┴────────────┴──────────────┴─────────────────────────────────────────────────┘
Difference is wakatime minus hackatime, in seconds.
```

Read the second table one row at a time. Each row is a pair of outcomes, one per engine, with the number of heartbeats that landed in it and what each engine credited for them.

- `capped` against `joined` (3 heartbeats, gaps of 300, 600 and 600 s): Hackatime stops at its 120 s timeout, WakaTime's 900 s timeout lets the whole gap through. 3 x 120 = 360 against 300 + 600 + 600 = 1,500, so WakaTime credits 1,140 s more.
- `capped` against `dropped` (2 heartbeats, gaps of 1,200 and 10,800 s): both gaps are over WakaTime's timeout, so it credits nothing, while Hackatime still credits 120 s for each. WakaTime credits 240 s less.
- `joined` against `joined` (5 heartbeats, gaps of 30 s): the engines agree.
- `first` against `first`: the first heartbeat of the day earns nothing in either.

The two differences add up to the difference in the totals: 1,140 - 240 = 900 = 1,650 - 750.

### Separating the rule from the timeout

The two defaults differ, so the table above mixes two causes. `--timeout` applies one timeout to both engines and shows the rule alone:

```text
$ heartline durations compare hackatime wakatime --timeout 900
hackatime (documented, timeout 900 s) against wakatime (documented, timeout 900 s), subject demo
┌───────────┬────────────┬──────────┐
│ engine    │ credited s │ server s │
├───────────┼────────────┼──────────┤
│ hackatime │ 3450.000   │ 3450     │
│ wakatime  │ 1650.000   │ 1650     │
└───────────┴────────────┴──────────┘
┌───────────┬──────────┬────────────┬─────────────┬────────────┬──────────────┬─────────────────────────────────────────────────┐
│ hackatime │ wakatime │ heartbeats │ hackatime s │ wakatime s │ difference s │ what happened                                   │
├───────────┼──────────┼────────────┼─────────────┼────────────┼──────────────┼─────────────────────────────────────────────────┤
│ capped    │ dropped  │ 2          │ 1800.000    │ 0.000      │ -1800.000    │ hackatime credited the timeout instead of the   │
│           │          │            │             │            │              │ longer gap, wakatime credited nothing for the   │
│           │          │            │             │            │              │ long gap                                        │
│ joined    │ joined   │ 8          │ 1650.000    │ 1650.000   │ +0.000       │ both credited the whole gap                     │
│ first     │ first    │ 1          │ 0.000       │ 0.000      │ +0.000       │ both started a chain                            │
└───────────┴──────────┴────────────┴─────────────┴────────────┴──────────────┴─────────────────────────────────────────────────┘
Difference is wakatime minus hackatime, in seconds.
```

With the same 900 s timeout the engines agree on every gap that fits (8 heartbeats, 1,650 s). The only disagreement left is the rule itself: a gap over the timeout earns the timeout (900 s each, 1,800 s) in Hackatime and nothing in WakaTime. That is the whole 1,800 s difference. So under Hackatime a long break is never free, and under WakaTime it is.

## Limits of this page

- Only two engines are described. A third, ported from Wakapi's `getLive`, is planned (backlog T019) and will add outcomes such as `split`, a duration cut at midnight or on a change of project.
- The example uses made-up heartbeats. It shows how the rules differ, not what any real server credits, and the `documented` label means exactly that.
- A real Hackatime total can also differ from heartline's because the server hides some heartbeats from the default scope (see the exclusion finding in architecture.md section 7.2). heartline cannot see those rules.
- Comparison runs without `--group-by`: grouped Hackatime pairs gaps differently from the global order, so the heartbeats would not line up one to one.
