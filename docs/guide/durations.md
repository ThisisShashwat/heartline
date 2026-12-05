# What the engines credit

The same heartbeats do not always make the same hours. A heartbeat says "something happened at this
time", and the hours are what a server **credits** for the gaps between heartbeats. Each server has
its own rule for a gap, and heartline has an **engine** for each rule:

| engine | rule | how sure we are of it |
|---|---|---|
| `hackatime` | a gap earns the lesser of the gap and **120 s** | `reference-sql`: Hackatime's own queries, copied from its source, give the same totals on every input tested |
| `wakatime` | a gap within the timeout (15 minutes by default) earns all of it, a longer one earns nothing | `documented`: from WakaTime's public description, not checked against the server |
| `wakapi` | the rule of Wakapi's source, with its 10 minute default | `reference-code`: ported from Wakapi's Go code |

The label travels with every number heartline prints, so a figure never looks more certain than it is.
[durations.md](../durations.md) has the rules in full, with a worked example.

## Credited time

This guide continues with the `demo` subject from [Import data](import.md).

```text
$ heartline durations --subject demo
hackatime (reference-sql), timeout 120 s, subject demo
Every gap between consecutive heartbeats earns the lesser of the gap and the timeout, so a long gap
still earns the timeout. The totals, grouped or not, match Hackatime's own queries, copied from its
source, on every input tested.
┌────────────┬────────────┬──────────┬────────────┐
│ heartbeats │ credited s │ server s │ lost s     │
├────────────┼────────────┼──────────┼────────────┤
│ 1883       │ 180397.000 │ 180397   │ 800147.000 │
└────────────┴────────────┴──────────┴────────────┘
```

The output says which engine ran and how sure it is, then the totals: the heartbeats counted, the
seconds credited, the same as the whole number the server would report, and the **lost** seconds, the
part of the gaps the rule did not credit. `--engine wakatime` or `--engine wakapi` picks another,
`--timeout S` changes the timeout, and `--group-by project` (or `language`, `category`, `editor` and
other columns, or `day`) splits the total.

```text
$ heartline durations --subject demo --group-by project
hackatime (reference-sql), timeout 120 s, subject demo
Every gap between consecutive heartbeats earns the lesser of the gap and the timeout, so a long gap
still earns the timeout. The totals, grouped or not, match Hackatime's own queries, copied from its
source, on every input tested.
┌────────────┬────────────┬──────────┬────────────┐
│ heartbeats │ credited s │ server s │ lost s     │
├────────────┼────────────┼──────────┼────────────┤
│ 1883       │ 180397.000 │ 180397   │ 800147.000 │
└────────────┴────────────┴──────────┴────────────┘
┌─────────────────┬────────────┬────────────┬──────────┬────────────┐
│ project         │ heartbeats │ credited s │ server s │ lost s     │
├─────────────────┼────────────┼────────────┼──────────┼────────────┤
│ synthetic-tools │ 772        │ 74563.000  │ 74563    │ 903756.000 │
│ synthetic-web   │ 596        │ 60465.000  │ 60465    │ 898749.000 │
│ synthetic-api   │ 515        │ 50461.000  │ 50461    │ 925811.000 │
└─────────────────┴────────────┴────────────┴──────────┴────────────┘
Gaps are measured inside each group, so the groups do not add up to the total.
```

`--tz Asia/Kolkata` decides where a local day starts for `--group-by day`, `--since` and `--until` take
a date, an ISO time or epoch seconds, and `--scope coding_only` leaves out the heartbeats that are not
coding. When a window or a scope leaves none of the subject's heartbeats, the command says so on
stderr (`warning: subject demo has 11 heartbeats (...) and none is in the window since ...`) before
it prints the zeros.

## Why two engines disagree

```text
$ heartline durations compare hackatime wakatime --subject demo
hackatime (reference-sql, timeout 120 s) against wakatime (documented, timeout 900 s), subject demo
┌───────────┬────────────┬──────────┐
│ engine    │ credited s │ server s │
├───────────┼────────────┼──────────┤
│ hackatime │ 180397.000 │ 180397   │
│ wakatime  │ 223575.000 │ 223575   │
└───────────┴────────────┴──────────┘
┌───────────┬──────────┬────────────┬─────────────┬────────────┬──────────────┬─────────────────────────────────────────────────┐
│ hackatime │ wakatime │ heartbeats │ hackatime s │ wakatime s │ difference s │ what happened                                   │
├───────────┼──────────┼────────────┼─────────────┼────────────┼──────────────┼─────────────────────────────────────────────────┤
│ capped    │ joined   │ 1130       │ 135600.000  │ 182378.000 │ +46778.000   │ hackatime credited the timeout instead of the   │
│           │          │            │             │            │              │ longer gap, wakatime credited the whole gap     │
│ capped    │ dropped  │ 30         │ 3600.000    │ 0.000      │ -3600.000    │ hackatime credited the timeout instead of the   │
│           │          │            │             │            │              │ longer gap, wakatime credited nothing for the   │
│           │          │            │             │            │              │ long gap                                        │
│ joined    │ joined   │ 722        │ 41197.000   │ 41197.000  │ +0.000       │ both credited the whole gap                     │
│ first     │ first    │ 1          │ 0.000       │ 0.000      │ +0.000       │ both started a chain                            │
└───────────┴──────────┴────────────┴─────────────┴────────────┴──────────────┴─────────────────────────────────────────────────┘
Difference is wakatime minus hackatime, in seconds.
```

The top table is each engine's total. The bottom one is the explanation: every heartbeat is credited
by both engines, and the rows group the heartbeats by what each did with the gap before it. In the row
where Hackatime `capped` the gap and WakaTime `joined` it, Hackatime credited the 120 s timeout where
WakaTime credited the whole gap, which is the larger part of the difference between the two totals.
Add `--timeout 900` to give both the same timeout and see what is left.

## Days and streaks

```text
$ heartline days --subject demo --limit 5 --as-of 2024-01-13
subject demo, days in UTC
┌────────────┬────────────┬────────────┬────────┐
│ day        │ heartbeats │ credited s │ counts │
├────────────┼────────────┼────────────┼────────┤
│ 2024-01-12 │ 171        │ 16453.000  │ yes    │
│ 2024-01-11 │ 168        │ 16052.000  │ yes    │
│ 2024-01-10 │ 170        │ 16249.000  │ yes    │
│ 2024-01-09 │ 168        │ 16119.000  │ yes    │
│ 2024-01-08 │ 171        │ 16444.000  │ yes    │
└────────────┴────────────┴────────────┴────────┘
5 older days, see --limit or --json.
Streak as of 2024-01-13: 6 days.
A day counts when its gaps, capped at the Hackatime timeout and measured inside the day, add up to
900 s or more, to the nearest second. Browsing heartbeats and heartbeats with no category are not
looked at. The streak is the days in a row ending today if it counts and yesterday if not, and at
most 1000.
```

lists the credited time of each local day and the current streak, **as Hackatime counts them**: a day
counts at 15 minutes of credit, from heartbeats that are not browsing. A streak is counted as of a
moment, which is now unless you say otherwise; `--as-of` fixes it, here to the day after the generated
data ends, so that the output below does not change from day to day.

## Checking heartline against a server

heartline never calls Hackatime or WakaTime, and never asks for your API key. To check its engine
against the real server, you fetch a listing yourself and give heartline the file:

```bash
curl -sS -H "Authorization: Bearer $HACKATIME_API_KEY" \
  "https://<your Hackatime host>/api/v1/my/heartbeats?start_time=2023-11-14T00:00:00Z&end_time=2023-11-15T00:00:00Z" \
  -o listing.json
```

```text
$ heartline verify listing.json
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

`verify` imports the listing, runs the Hackatime engine over the same window and compares its total
with the `total_seconds` the server wrote in the listing. It exits with status 0 when they match and 1
when they do not, and says which side is larger. The same command takes a Hackatime **export** and
compares the engine with the export's own `total_duration_seconds`, within a stated bound
([durations.md](../durations.md), "Checking an export"). Keep the listing out of any repository: it
holds your real heartbeats. The curl route and its parameters are marked unverified there: they were
read from Hackatime's source and have not been run against a server.

Next: [sessions and breakdowns](sessions.md).
