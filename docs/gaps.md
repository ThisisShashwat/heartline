# Gaps

A gap is the time between two consecutive heartbeats. Every duration engine turns gaps into credited time, and most of what the engines disagree about is what to do with a long one. `heartline gaps` shows how the gaps of a subject are spread, which are the longest, and for each engine how many gaps it credits less than in full and how many seconds that costs. The engines are in [durations.md](durations.md), the sessions the gaps fall into in [sessions.md](sessions.md).

## An example

The synthetic day of [durations.md](durations.md): 11 made-up heartbeats, so 10 gaps of 30, 30, 30, 300, 30, 1,200, 600, 600, 10,800 and 30 s. Nothing in it is real data.

```text
$ heartline gaps --top 3
subject demo, 10 gaps between heartbeats
┌─────────────────┬──────┬───────┬─────────────┐
│ gap             │ gaps │ share │ gap seconds │
├─────────────────┼──────┼───────┼─────────────┤
│ 0 s             │ 0    │ 0.0%  │ 0.000       │
│ (0, 1] s        │ 0    │ 0.0%  │ 0.000       │
│ (1, 5] s        │ 0    │ 0.0%  │ 0.000       │
│ (5, 15] s       │ 0    │ 0.0%  │ 0.000       │
│ (15, 30] s      │ 5    │ 50.0% │ 150.000     │
│ (30, 60] s      │ 0    │ 0.0%  │ 0.000       │
│ (60, 120] s     │ 0    │ 0.0%  │ 0.000       │
│ (120, 300] s    │ 1    │ 10.0% │ 300.000     │
│ (300, 600] s    │ 2    │ 20.0% │ 1200.000    │
│ (600, 900] s    │ 0    │ 0.0%  │ 0.000       │
│ (900, 1800] s   │ 1    │ 10.0% │ 1200.000    │
│ (1800, 3600] s  │ 0    │ 0.0%  │ 0.000       │
│ (3600, 10800] s │ 1    │ 10.0% │ 10800.000   │
│ > 10800 s       │ 0    │ 0.0%  │ 0.000       │
└─────────────────┴──────┴───────┴─────────────┘
longest gaps, times in UTC
┌───┬─────────────────────┬─────────────────────┬───────────┬────────────────┬───────────────┐
│ # │ start               │ end                 │ gap s     │ project before │ project after │
├───┼─────────────────────┼─────────────────────┼───────────┼────────────────┼───────────────┤
│ 1 │ 2023-11-14 09:47:00 │ 2023-11-14 12:47:00 │ 10800.000 │ demo           │ demo          │
│ 2 │ 2023-11-14 09:07:00 │ 2023-11-14 09:27:00 │ 1200.000  │ demo           │ demo          │
│ 3 │ 2023-11-14 09:37:00 │ 2023-11-14 09:47:00 │ 600.000   │ demo           │ demo          │
└───┴─────────────────────┴─────────────────────┴───────────┴────────────────┴───────────────┘
┌───────────────────────────┬───────────┬──────┬─────────────┬───────────────┬───────────┐
│ engine                    │ timeout s │ gaps │ at or above │ short of full │ lost s    │
├───────────────────────────┼───────────┼──────┼─────────────┼───────────────┼───────────┤
│ hackatime (reference-sql) │ 120       │ 10   │ 5 (50.0%)   │ 5             │ 12900.000 │
│ wakatime (documented)     │ 900       │ 10   │ 2 (20.0%)   │ 2             │ 12000.000 │
│ wakapi (reference-code)   │ 600       │ 10   │ 4 (40.0%)   │ 4             │ 13200.000 │
└───────────────────────────┴───────────┴──────┴─────────────┴───────────────┴───────────┘
A bin includes its upper edge: a gap of exactly 120 s is in (60, 120].
at or above: gaps of at least the engine's timeout.
short of full: gaps it credits less than all of.
lost s is what those gaps are short by.
wakapi leaves some heartbeats out first.
```

## Reading it

**The histogram.** Every gap is in one bin. A bin includes its upper edge, so a gap of exactly 120 s is in `(60, 120]`, the last bin Hackatime credits in full. The edges include the three engines' timeouts (120, 600 and 900 s), so the bins to the right of an engine's edge are the gaps that engine treats as long. Empty bins are shown so reports of different subjects line up. `gap seconds` is the gaps' own total, not what an engine credits: here 150 + 300 + 1,200 + 1,200 + 10,800 = 13,650 s.

**The longest gaps.** Each row is a gap, with the times of the two heartbeats it lies between and the project of each. Equal gaps are listed latest first. A run of long gaps at the same hour, or a long gap between two heartbeats of different projects, is what a reviewer wants to look at.

**The engines.** For each engine, from its own credit table:

- `at or above` is how many gaps are at least the engine's timeout, and their share of the engine's gaps.
- `short of full` is how many gaps the engine credits less than all of. For Hackatime and WakaTime that is the gaps above the timeout, so a gap of exactly the timeout counts under `at or above` and not under `short of full`. For Wakapi, whose comparison is strict, a gap of exactly 600 s is dropped, so it counts under both, and so does the gap across local midnight.
- `lost s` is what those gaps are short by, added up. Hackatime credits the timeout for a long gap and so loses the rest: (300 − 120) + (1,200 − 120) + 2 × (600 − 120) + (10,800 − 120) = 12,900 s. WakaTime credits nothing for a long gap and loses all of it: 1,200 + 10,800 = 12,000 s. Wakapi: the two gaps of exactly 600 s, the 1,200 s gap and the 10,800 s gap, 13,200 s.

The lost seconds are the 13,650 s of gaps less what each engine credits (750, 1,650 and 450 s in durations.md). Tests check all three figures on this day, and on generated heartbeats they check Hackatime's lost seconds against the sum of each gap's excess over the timeout and WakaTime's against the sum of the gaps above it.

## Options

| Option | Meaning |
|---|---|
| `--engine NAME` | An engine to measure with; repeat for more. All of them when left out. |
| `--timeout SECONDS` | One timeout for every engine. Each engine's own when left out. |
| `--scope`, `--since`, `--until`, `--tz` | As for `durations`: the heartbeats that make the chain, and the zone the times are shown in. |
| `--top N` | How many longest gaps to list. 10 by default. |
| `--subject`, `--db`, `--json` | As for the other commands. `--json` has every bin, the longest gaps and the engine numbers. |

## What it does not show

- **Wakapi's chain is its own.** It removes heartbeats of type `app` and category `ai coding` before measuring, so its `gaps` can be fewer than the histogram's, and a gap it measures can span a heartbeat the histogram splits at.
- **The histogram is one chain for every engine.** A gap between two heartbeats of different projects counts here as one gap. Hackatime's grouped numbers (`heartline breakdown`, [breakdown.md](breakdown.md)) measure gaps inside groups instead.
- **Nothing here says why a gap is long.** A reviewer reads the times and the projects; heartline flags no gap as suspicious (flags are milestone 6).
