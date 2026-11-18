# Duration engines

An engine turns heartbeats into credited time. heartline has more than one because the tools that pay or report hours disagree, and the disagreement is mostly a difference in rule, not in data. This page explains the rules and shows, on one synthetic day, where two engines part ways. The design is in [architecture.md](architecture.md) section 7.

## What an engine does

An engine looks at one subject's heartbeats in time order and gives each one a credit: the seconds its gap to the previous heartbeat earns. The first heartbeat has no gap and earns nothing. Totals, per-project numbers and comparisons are sums over that credit table.

| Engine | A gap earns | Default timeout | How far to trust it |
|---|---|---|---|
| `hackatime` | the lesser of the gap and the timeout, so a long gap still earns the timeout | 120 s | `reference-sql`: the totals, grouped or not, are held to the queries copied from Hackatime's source (`src/heartline/durations/reference/`) on every generated input |
| `wakatime` | the whole gap when it is within the timeout, and nothing when it is longer | 900 s | `documented`: follows WakaTime's documentation, which cannot be checked against the closed server |
| `wakapi` | the whole gap when it is below the timeout (strictly), and nothing when it is not, inside one local day and with the credit given to the duration the gap extends | 600 s | `reference-code`: ported from Wakapi's source and held to a literal port of its loop on every generated input, never run against Wakapi itself |

Three labels exist. `reference-sql` means the engine runs a query copied from the upstream code, `reference-code` a port of upstream code that is checked against a literal port of the code's own loop, and `documented` a reading of documentation or of the rule only. `heartline durations` prints the label next to every number, so the trust level is never out of sight.

Every total comes in two forms. The float sum is exact to the heartbeats' own precision. The server style total is the whole number a server reports, and it rounds halves to the even neighbour (a total of 2.5 s is shown as 2, and 3.5 s as 4), which is what a Postgres cast of a float does and what DuckDB's cast of a DOUBLE does.

## A synthetic day, three engines

[examples/synthetic-day.json](examples/synthetic-day.json) holds 11 made-up heartbeats in the `wakatime-cli-json` shape. Nothing in it is real data.

| Time (UTC) | Gap | `hackatime` credits (timeout 120 s) | `wakatime` credits (timeout 900 s) | `wakapi` credits (timeout 600 s) |
|---|---|---|---|---|
| 09:00:00 | first | 0 | 0 | 0 |
| 09:00:30 | 30 s | 30 | 30 | 30 |
| 09:01:00 | 30 s | 30 | 30 | 30 |
| 09:01:30 | 30 s | 30 | 30 | 30 |
| 09:06:30 | 300 s | 120 | 300 | 300 |
| 09:07:00 | 30 s | 30 | 30 | 30 |
| 09:27:00 | 1,200 s | 120 | 0 | 0 |
| 09:37:00 | 600 s | 120 | 600 | 0 |
| 09:47:00 | 600 s | 120 | 600 | 0 |
| 12:47:00 | 10,800 s | 120 | 0 | 0 |
| 12:47:30 | 30 s | 30 | 30 | 30 |
| Total | | 750 | 1,650 | 450 |

The two 600 s gaps show the boundary: WakaTime's timeout is 900 s and lets them through, and Wakapi's is 600 s with a strict comparison, so a gap of exactly 600 s earns nothing there.

Import it and compare the first two engines. Each engine uses its own default timeout:

```text
$ heartline durations compare hackatime wakatime
hackatime (reference-sql, timeout 120 s) against wakatime (documented, timeout 900 s), subject demo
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
hackatime (reference-sql, timeout 900 s) against wakatime (documented, timeout 900 s), subject demo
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

### The third engine, Wakapi

Wakapi builds durations: a run of heartbeats that are close together and alike. Each heartbeat adds the gap since the previous one to the duration it extends, when that gap is below the timeout. Whatever else Wakapi does, the credit per gap comes out as the table above shows, and `compare` takes any two engines:

```text
$ heartline durations compare hackatime wakapi
hackatime (reference-sql, timeout 120 s) against wakapi (reference-code, timeout 600 s), subject demo
┌───────────┬────────────┬──────────┐
│ engine    │ credited s │ server s │
├───────────┼────────────┼──────────┤
│ hackatime │ 750.000    │ 750      │
│ wakapi    │ 450.000    │ 450      │
└───────────┴────────────┴──────────┘
┌───────────┬─────────┬────────────┬─────────────┬──────────┬──────────────┬────────────────────────────────────────────────────┐
│ hackatime │ wakapi  │ heartbeats │ hackatime s │ wakapi s │ difference s │ what happened                                      │
├───────────┼─────────┼────────────┼─────────────┼──────────┼──────────────┼────────────────────────────────────────────────────┤
│ capped    │ dropped │ 4          │ 480.000     │ 0.000    │ -480.000     │ hackatime credited the timeout instead of the      │
│           │         │            │             │          │              │ longer gap, wakapi credited nothing for the long   │
│           │         │            │             │          │              │ gap                                                │
│ capped    │ joined  │ 1          │ 120.000     │ 300.000  │ +180.000     │ hackatime credited the timeout instead of the      │
│           │         │            │             │          │              │ longer gap, wakapi credited the whole gap          │
│ joined    │ joined  │ 5          │ 150.000     │ 150.000  │ +0.000       │ both credited the whole gap                        │
│ first     │ first   │ 1          │ 0.000       │ 0.000    │ +0.000       │ both started a chain                               │
└───────────┴─────────┴────────────┴─────────────┴──────────┴──────────────┴────────────────────────────────────────────────────┘
Difference is wakapi minus hackatime, in seconds.
```

- `capped` against `dropped` (4 heartbeats, gaps of 1,200, 600, 600 and 10,800 s): none is below Wakapi's 600 s timeout, the two of exactly 600 s included, so Wakapi credits nothing, and Hackatime credits 120 s for each: 480 against 0.
- `capped` against `joined` (1 heartbeat, the 300 s gap): Wakapi credits the whole gap, Hackatime stops at 120 s. 300 against 120.
- `joined` against `joined` (5 heartbeats of 30 s) and `first` against `first` agree. The differences add up: -480 + 180 = -300 = 450 - 750.

On this day Wakapi has no reason to cut a duration other than the gaps. It also starts a new duration, while still crediting the gap, when the project, language, editor, OS, machine, category, AI model, branch or file extension changes, which is why `compare` can show a `split` outcome. It never credits a gap that crosses local midnight (`--tz` names the zone, UTC when left out), and it drops heartbeats of type `app` and category `ai coding` before anything else, so such a heartbeat does not split a gap or count. Grouped, each gap goes to the group of the heartbeat before it, as Wakapi credits the duration being extended, so the groups add up to the total (Hackatime's grouped numbers do not). Not modelled: Wakapi's ingest, which rounds times to the millisecond, fills in a missing category and canonicalises names, and its per-user language mappings.

**How far this is checked.** Wakapi's Go source is vendored and read, not run: no Wakapi server is involved. `tests/durations/wakapi_port.py` is a literal Python port of `getLive`'s loop, with the state it keeps (the duration being extended), and `tests/durations/test_wakapi.py` runs it beside the engine on every generated input: the totals, the totals per project and per local day, and the number of durations are equal. The engine itself is a query, because that state is always the previous heartbeat. Hand traces, the extension rule, each hashed field and the boundary have their own tests, and the fields that make up the group hash are read out of the Go struct by a test.

## Grouping: by project, by day

`heartline durations --group-by project` measures gaps only between heartbeats of the same project, which is how Hackatime's grouped `duration_seconds` works. Two things follow, and the command prints a note about them. A gap between two projects belongs to neither, so it is lost. A gap inside one project can also span another project's heartbeats, and then both projects count that stretch, so the groups can add up to more than the total as well as less. A heartbeat with no project is a group of its own.

`--group-by day` groups by the local calendar day, which is what Hackatime's `daily_durations` does, and `--tz` names the zone (`--tz Asia/Kolkata`, UTC when left out). A gap is measured inside one day only, so the gap that crosses local midnight earns nothing: heartbeats at 23:59:00, 23:59:30, 00:00:30 and 00:01:30 earn 30 s on the first day and 60 s on the second, and the 60 s between 23:59:30 and 00:00:30 is credited to no day. The same four heartbeats in a zone where they share a day earn 150 s. `tests/commands/test_durations.py` runs these commands, and `tests/durations/test_days.py` checks the day of every heartbeat against Python's own `zoneinfo`, over a year that includes the daylight saving changes of New York and Auckland.

Both groupings are held to the queries in `src/heartline/durations/reference/`, copied from Hackatime's source: `tests/durations/test_reference.py` runs them beside the engine on every generated input. Hackatime's grouped query takes one group value, heartline accepts several and partitions by the tuple, which upstream does not do, so that part has no upstream query to be held to.

## Days and streaks

`heartline days` lists the credited time of each local day and the streak as Hackatime counts it. A day counts when its gaps, capped at the Hackatime timeout and measured inside the day, add up to 900 s (15 minutes) or more, to the nearest second, so 899.5 s counts and 899.25 s does not. Heartbeats in the category `browsing`, and heartbeats with no category, are not looked at, and `--exclude-browser-time` also leaves out browser editors. The streak is the number of counting days in a row ending today if today counts and yesterday if it does not, and never more than 1,000. `--tz` sets the zone the days are cut in, so the same heartbeats can be one counting day in UTC and two days that do not count in Asia/Kolkata, and `--as-of` fixes the moment the streak is counted at, because "today" moves. Like `--since` and `--until`, it takes epoch seconds, a date or an ISO 8601 time, and a date or a time with no offset is read in `--tz`, so `--tz America/New_York --as-of 2023-11-17` is the midnight that starts the 17th there. `tests/sessions/test_days.py` and `tests/commands/test_days.py` hold the worked cases.

## Checking against the server

Hackatime's API listing is the one place the server states its own total. `GET /api/v1/my/heartbeats` returns `{start_time, end_time, total_seconds, heartbeats}`, where `total_seconds` is the whole number of seconds the server credits for exactly those heartbeats. `heartline verify` imports the listing into a throwaway database, runs the `hackatime` engine over the same window and compares the two. The window includes both ends, because the server selects `time >= start_time AND time <= end_time`.

heartline never calls the API. You fetch the listing with your own key and give heartline the file:

```sh
curl -sS -H "Authorization: Bearer $HACKATIME_API_KEY" \
  "https://<your Hackatime host>/api/v1/my/heartbeats" -o listing.json
```

What is and is not checked here. Read from Hackatime's controller (`app/controllers/api/v1/my/heartbeats_controller.rb` at `64955ee0`, vendored in run 006): the action `index` takes the query parameters `start_time` and `end_time` (each read with Ruby's `Time.parse`, so give an offset, such as `2023-11-14T00:00:00Z`, because a bare time is read in the server's zone, and both default to today), selects `time >= start AND time <= end` ordered by time, and renders `total_seconds` from that same relation, so `total_seconds` is the engine's rule over the window with both ends included. It accepts an API key as a bearer or basic credential with the `read` scope. The path `/api/v1/my/heartbeats` is from `config/routes.rb` (vendored in run 007: `namespace :api`, `namespace :v1`, `namespace :my`, `get "heartbeats"`), and no response has been captured: add the parameters to the command above, for example `"https://<your Hackatime host>/api/v1/my/heartbeats?start_time=2023-11-14T00:00:00Z&end_time=2023-11-15T00:00:00Z"`, and read your Hackatime's API documentation before relying on it. Keep the file out of any repository. It holds your real heartbeats, one `ip_address` per row among them. `heartline verify` reads only the file, stores nothing and drops `ip_address` on import.

[examples/synthetic-listing.json](examples/synthetic-listing.json) is the synthetic day again, in the listing's shape, with `total_seconds` set to the 750 s the `hackatime` engine credits for it. It verifies (exit status 0):

```text
$ heartline verify docs/examples/synthetic-listing.json
MATCH: heartline reaches the server's total.
┌──────────────────────┬─────────────┬───────────────────┬────────────┐
│ server total_seconds │ heartline s │ heartline whole s │ difference │
├──────────────────────┼─────────────┼───────────────────┼────────────┤
│ 750                  │ 750.000     │ 750               │ +0         │
└──────────────────────┴─────────────┴───────────────────┴────────────┘
window 2023-11-14 09:00:00Z to 2023-11-14 12:47:30Z (both ends included)
11 heartbeats counted
engine hackatime (reference-sql), timeout 120 s
```

A difference exits with status 1, names the larger side and lists what to look at. Trying another timeout is the quickest way to see whether a mismatch is a timeout question:

```text
$ heartline verify docs/examples/synthetic-listing.json --timeout 900
DIFFERENT: heartline is larger by 2700 s.
┌──────────────────────┬─────────────┬───────────────────┬────────────┐
│ server total_seconds │ heartline s │ heartline whole s │ difference │
├──────────────────────┼─────────────┼───────────────────┼────────────┤
│ 750                  │ 3450.000    │ 3450              │ +2700      │
└──────────────────────┴─────────────┴───────────────────┴────────────┘
window 2023-11-14 09:00:00Z to 2023-11-14 12:47:30Z (both ends included)
11 heartbeats counted
engine hackatime (reference-sql), timeout 900 s
  - The server computes the rows and the total from one query, so look at the window, whether the file was cut short, and the 
timeout (try --timeout).
```

How to read a result. The server's total is a whole number, so heartline rounds its own float total the same way before comparing (half to the even neighbour, see above). Rows the server had soft-deleted (`deleted_at` set) are left out on import and reported as `deleted`, since the server does not count them either. Any other rejected row is reported too, because it is missing from heartline's total. A match on a real listing is the strongest evidence that the port is right. The engine's SQL already agrees with the query copied from Hackatime's source, so a mismatch most likely comes from the data or the window. One thing no local test can rule out is a difference between the server's Postgres and DuckDB in arithmetic or rounding (architecture.md section 7.3, layer 5).

### Checking an export

A Hackatime export carries an oracle of its own. `export_info.total_duration_seconds` is `duration_seconds` over exactly the rows written (`HeartbeatExportJob` takes the rows and the total from one relation), so `heartline verify` takes an export as well as a listing, tells them apart by their first keys, and runs the engine over every row of the file: there is no window to get wrong. The export's own `total_heartbeats` is checked against the rows read, and a shortfall is printed as a warning, because a file cut short is the first thing that makes the totals differ.

What an export cannot give is exact agreement. Its `time` is written as `Time.at(t).iso8601`, which has no fractional digits, while the server summed the full times. (That is Ruby's default and was read, not seen in a real export. If a real export carries fractions the difference is smaller and the bound below still holds.) So the engine, which sees times cut down to a whole second, can be off by a bounded amount, and `verify` reports a difference inside the bound as a match, with the difference shown:

- **The bound.** Cutting a time down changes it by less than a second. A gap that is not capped changes by the difference of those two cuts, so along a run of uncapped gaps the changes cancel and leave less than 1 s however long the run is. A capped gap, and a gap capped on one side only, adds less than 1 s more and ends the run. So the totals differ by less than `c + 1` seconds, where `c` is the number of gaps capped on either side, and because the cut times are whole seconds that is at most the number of exported gaps above the timeout less 1 s (119 s by default). Both totals are then rounded to whole seconds, and the rounded numbers differ by a whole number below `c + 2`, so by at most `c + 1`. `verify` prints this number as the bound for the file.
- **How it was checked.** `tests/durations/test_verify.py` builds exports from generated true times (including gaps within a few seconds of the cap), writes them cut to whole seconds, takes the server's number from the executable spec on the true times, and requires the float totals to differ by less than the bound and the whole-second ones to match; a total that is off by more than twice the bound must not. A hand-built case shows that a gap cut to exactly the timeout has to count: a true 120.9 s gap becomes 120 s, two runs either side of it cannot cancel, and the totals differ by 2 s although no exported gap is above the timeout.
- **What it is worth.** A listing verifies exactly. An export can only be shown not to disagree by more than the bound, and a long history has many gaps over the cap, so the bound grows. Use a listing when you need an exact answer, and an export when you only have the file.

[examples/synthetic-export.json](examples/synthetic-export.json) is the synthetic day as an export, with whole-second times and a `total_duration_seconds` of 749, the number a server could report for times that had fractions: heartline sums the cut times to 750. The bound is 6 (1, and one for each of the five gaps above 119 s), so it is a match with the difference shown (exit status 0):

```text
$ heartline verify docs/examples/synthetic-export.json
MATCH within the bound: heartline is larger by 1 s, and the export's whole-second times allow that.
┌───────────────────────────────┬─────────────┬───────────────────┬────────────┐
│ server total_duration_seconds │ heartline s │ heartline whole s │ difference │
├───────────────────────────────┼─────────────┼───────────────────┼────────────┤
│ 749                           │ 750.000     │ 750               │ +1         │
└───────────────────────────────┴─────────────┴───────────────────┴────────────┘
11 heartbeats counted
engine hackatime (reference-sql), timeout 120 s
An export's times are whole seconds and the server summed the full ones, so the totals can differ by up to 6 s here: 1 s, and 1 s
more for each gap above 119 s, the timeout less 1 s (docs/durations.md).
```

A difference beyond the bound exits with status 1, as for a listing, and says how large the bound was.

## Limits of this page

- The example day has no change of project and no midnight, so it does not show the `split` outcome of the Wakapi engine (a duration cut at local midnight or on a change of project, file extension and so on). `tests/commands/test_durations.py` has a comparison that does.
- The example uses made-up heartbeats. It shows how the rules differ, not what any real server credits. The `reference-sql` label says the SQL agrees with Hackatime's query, not that a server would agree with this data.
- The server hides some heartbeats from every read through exclusion rules (architecture.md section 7.2). That cannot make a listing or an export disagree with its own total, because the rows and the total come from one relation, but heartline cannot see the rules or tell that any exist.
- Comparison runs without `--group-by`: grouped Hackatime pairs gaps differently from the global order, so the heartbeats would not line up one to one.
