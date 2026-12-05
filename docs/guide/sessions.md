# Sessions, breakdowns and gaps

Totals hide how the time was spent. These three commands show its shape: when the work started and
stopped, what it was spent on, and where the long pauses were. They read the `demo` subject from
[Import data](import.md).

## Sessions

A **session** is a run of heartbeats with no gap longer than a threshold between them. The threshold is
15 minutes unless you say otherwise ([sessions.md](../sessions.md) explains why not 2).

```text
$ heartline sessions --subject demo --limit 3
subject demo, a session ends after 900 s without a heartbeat
#                    30
start (UTC)          2024-01-12 15:56:16
wall s               3761.000
heartbeats           33
hackatime s (ratio)  3019.000 (0.80)
wakatime s (ratio)   3761.000 (1.00)
wakapi s (ratio)     3761.000 (1.00)
writes               0.18
project              synthetic-tools 70% +1
language             Python 91% +2

#                    29
start (UTC)          2024-01-12 13:37:43
wall s               7407.000
heartbeats           57
hackatime s (ratio)  5506.000 (0.74)
wakatime s (ratio)   7407.000 (1.00)
wakapi s (ratio)     6122.000 (0.83)
writes               0.16
project              synthetic-tools 86% +1
language             Python 96% +1

#                    28
start (UTC)          2024-01-12 09:22:29
wall s               9442.000
heartbeats           81
hackatime s (ratio)  7688.000 (0.81)
wakatime s (ratio)   9442.000 (1.00)
wakapi s (ratio)     9442.000 (1.00)
writes               0.21
project              synthetic-tools 59% +2
language             Python 47% +3

┌───────────────────────────┬───────────┬───────────────────┬────────────────────┬────────────┐
│ engine                    │ timeout s │ inside sessions s │ between sessions s │ total s    │
├───────────────────────────┼───────────┼───────────────────┼────────────────────┼────────────┤
│ hackatime (reference-sql) │ 120       │ 176797.000        │ 3600.000           │ 180397.000 │
│ wakatime (documented)     │ 900       │ 223575.000        │ 0.000              │ 223575.000 │
│ wakapi (reference-code)   │ 600       │ 214164.000        │ 0.000              │ 214164.000 │
└───────────────────────────┴───────────┴───────────────────┴────────────────────┴────────────┘
s (ratio): what the engine credits for the gaps inside the session, and that over wall s.
Between sessions is the credit of the gap into each session's first heartbeat.
A ratio of - is a session of one instant.
writes is the share of heartbeats that write, among those that say.
project and language: the most common value, and how many others.
28 older sessions, see --limit or --json.
```

Each block is one session, newest first: when it started, its wall time, its heartbeats, the credit of
the gaps inside it under each engine with that credit's ratio to the wall time, the share of
heartbeats that write, and the most common project and language. The first table does not fit 130
columns without cutting a value, so it is printed as a block for each row; in a window of about 160
columns it is one table with a row for each session. The second table is what each engine credits
inside sessions, between them and in total. A session of one heartbeat has a ratio of `-`.

`--threshold S` changes what ends a session, `--min-seconds S` hides short sessions, `--engine NAME`
(repeatable) picks the engines shown, and `--tz` sets the zone of the start times. A session you are
curious about is a number in the first column: the dashboard opens it with its flags and features
([Dashboard and API](dashboard.md)).

## Breakdowns

```text
$ heartline breakdown --subject demo
hackatime (reference-sql), timeout 120 s, subject demo
credited time by project, attribution group
Gaps are measured inside each group, so the groups do not add up to the total.
┌─────────────────┬────────────┬────────────┬──────────┬───────┐
│ project         │ heartbeats │ credited s │ server s │ share │
├─────────────────┼────────────┼────────────┼──────────┼───────┤
│ synthetic-tools │ 772        │ 74563.000  │ 74563    │ 41.3% │
│ synthetic-web   │ 596        │ 60465.000  │ 60465    │ 33.5% │
│ synthetic-api   │ 515        │ 50461.000  │ 50461    │ 28.0% │
└─────────────────┴────────────┴────────────┴──────────┴───────┘
The rows add up to 185489.000 s against 180397.000 s ungrouped: 5092.000 s more.
A group's gap can span the heartbeats of another group.
```

splits the credited time by project, which is what `--by` is when you leave it out. `--by` takes
`project`, `language`, `category`, `editor`, `operating_system` or `machine`.

**Read the lines around the table.** A gap between two heartbeats of different projects does not
belong to either project in any natural way, so there are two splits and they give different numbers.
`--attribution group` (the default) measures gaps between heartbeats of the same project, as
Hackatime's grouped query does: a gap that crosses projects is credited to nobody and a gap inside one
project can span another's heartbeats, so the rows can add up to less or more than the total, and the
output says by how much. `--attribution owner` gives each gap to the one heartbeat the engine assigns
it to (under Hackatime, the one that ends it), so the rows always add up:

```text
$ heartline breakdown --subject demo --by language --attribution owner
hackatime (reference-sql), timeout 120 s, subject demo
credited time by language, attribution owner
Each gap goes to the heartbeat the engine gives it to, so the rows add up to the total.
heartbeats is how many heartbeats carry the value.
┌────────────┬────────────┬────────────┬──────────┬───────┐
│ language   │ heartbeats │ credited s │ server s │ share │
├────────────┼────────────┼────────────┼──────────┼───────┤
│ Python     │ 1072       │ 101613.000 │ 101613   │ 56.3% │
│ TypeScript │ 511        │ 50188.000  │ 50188    │ 27.8% │
│ JSON       │ 156        │ 14914.000  │ 14914    │ 8.3%  │
│ Markdown   │ 144        │ 13682.000  │ 13682    │ 7.6%  │
└────────────┴────────────┴────────────┴──────────┴───────┘
The rows add up to the total, 180397.000 s.
```

[breakdown.md](../breakdown.md) works both through on an example where they differ.

## Gaps

```text
$ heartline gaps --subject demo --top 3
subject demo, 1882 gaps between heartbeats
┌─────────────────┬──────┬───────┬─────────────┐
│ gap             │ gaps │ share │ gap seconds │
├─────────────────┼──────┼───────┼─────────────┤
│ 0 s             │ 0    │ 0.0%  │ 0.000       │
│ (0, 1] s        │ 16   │ 0.9%  │ 16.000      │
│ (1, 5] s        │ 38   │ 2.0%  │ 127.000     │
│ (5, 15] s       │ 69   │ 3.7%  │ 718.000     │
│ (15, 30] s      │ 90   │ 4.8%  │ 2135.000    │
│ (30, 60] s      │ 178  │ 9.5%  │ 7989.000    │
│ (60, 120] s     │ 331  │ 17.6% │ 30212.000   │
│ (120, 300] s    │ 1082 │ 57.5% │ 158939.000  │
│ (300, 600] s    │ 34   │ 1.8%  │ 14028.000   │
│ (600, 900] s    │ 14   │ 0.7%  │ 9411.000    │
│ (900, 1800] s   │ 8    │ 0.4%  │ 8708.000    │
│ (1800, 3600] s  │ 5    │ 0.3%  │ 11774.000   │
│ (3600, 10800] s │ 5    │ 0.3%  │ 28383.000   │
│ > 10800 s       │ 12   │ 0.6%  │ 708104.000  │
└─────────────────┴──────┴───────┴─────────────┘
longest gaps, times in UTC
┌───┬─────────────────────┬─────────────────────┬────────────┬─────────────────┬─────────────────┐
│ # │ start               │ end                 │ gap s      │ project before  │ project after   │
├───┼─────────────────────┼─────────────────────┼────────────┼─────────────────┼─────────────────┤
│ 1 │ 2024-01-03 16:42:26 │ 2024-01-05 09:25:20 │ 146574.000 │ synthetic-tools │ synthetic-web   │
│ 2 │ 2024-01-05 22:34:13 │ 2024-01-07 08:12:04 │ 121071.000 │ synthetic-api   │ synthetic-web   │
│ 3 │ 2024-01-08 16:59:40 │ 2024-01-09 13:02:38 │ 72178.000  │ synthetic-web   │ synthetic-tools │
└───┴─────────────────────┴─────────────────────┴────────────┴─────────────────┴─────────────────┘
┌───────────────────────────┬───────────┬──────┬──────────────┬───────────────┬────────────┐
│ engine                    │ timeout s │ gaps │ at or above  │ short of full │ lost s     │
├───────────────────────────┼───────────┼──────┼──────────────┼───────────────┼────────────┤
│ hackatime (reference-sql) │ 120       │ 1882 │ 1189 (63.2%) │ 1160          │ 800147.000 │
│ wakatime (documented)     │ 900       │ 1882 │ 30 (1.6%)    │ 30            │ 756969.000 │
│ wakapi (reference-code)   │ 600       │ 1882 │ 44 (2.3%)    │ 44            │ 766380.000 │
└───────────────────────────┴───────────┴──────┴──────────────┴───────────────┴────────────┘
A bin includes its upper edge: a gap of exactly 120 s is in (60, 120].
at or above: gaps of at least the engine's timeout.
short of full: gaps it credits less than all of.
lost s is what those gaps are short by.
wakapi leaves some heartbeats out first.
```

The histogram counts the gaps between consecutive heartbeats, with bins whose edges include each
engine's timeout (120, 600 and 900 s). The next lines are the longest gaps with the project either
side. At the end, for each engine, how many gaps it credits less than in full and the seconds that
costs. This is where a reviewer sees that most of a person's lost time is a few long pauses and not
many small ones, or the opposite.

Next: [flags](flags.md).
