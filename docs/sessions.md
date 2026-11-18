# Sessions

A session is one stint of work: a run of heartbeats where no gap is longer than a threshold. `heartline sessions` lists them with what each duration engine credits for them, so a reviewer can see how much of a stint's wall time a server counts, and what it was spent on. The design is in [architecture.md](architecture.md) section 7 and the choice of threshold in [decisions.md](decisions.md) ("Sessions are 15 minutes apart"). The engines are in [durations.md](durations.md).

## The rule

Heartbeats are put in time order. A heartbeat starts a new session when it is the first one, or when its gap to the one before is **more** than the threshold. A gap of exactly the threshold stays in the session, and heartbeats at the same time never split one. The threshold is 900 s (15 minutes) unless `--threshold` says otherwise. Sessions are numbered from 0 in time order, which is the `#` column and does not change when `--limit` or `--min-seconds` hides some.

The scope and the window (`--scope`, `--since`, `--until`) narrow the heartbeats first, the way they do for the engines, so a session is made of the heartbeats an engine would look at: under `--scope coding_only` a browsing heartbeat in the middle of a stint is not there, and the gap is measured across it.

## What is shown for each session

| Column | Meaning |
|---|---|
| `start` | The first heartbeat's time, as a wall clock in `--tz` (UTC by default). |
| `wall s` | The last heartbeat's time minus the first. A session of one heartbeat has 0. |
| `heartbeats` | How many. |
| `<engine> s (ratio)` | What the engine credits for the gaps **inside** the session, and that over `wall s`. The ratio is `-` for a session of one instant. |
| `writes` | The share of heartbeats with `is_write` true, among the heartbeats that say. A heartbeat with no `is_write` is left out of both sides, so a session with none that say shows `-`. |
| `project`, `language` | The most common value with its share of the heartbeats, and how many other values there are (`a 75% +1`). `(none)` is the heartbeats that have no value. By count of heartbeats, not by time. |

The second table adds up each engine's credit. A credit-table row belongs to the heartbeat that ends its gap, so the gap into a session's first heartbeat is between two sessions and belongs to neither. For each engine, **inside sessions plus between sessions is the engine's total** over the same heartbeats, and a test holds that on generated data for every engine.

## An example

The synthetic day of [durations.md](durations.md), with two engines. Nothing in it is real data.

```text
$ heartline sessions --engine hackatime --engine wakatime
subject demo, a session ends after 900 s without a heartbeat
┌───┬─────────────────────┬──────────┬────────────┬─────────────────────┬────────────────────┬────────┬───────────┬─────────────┐
│ # │ start (UTC)         │ wall s   │ heartbeats │ hackatime s (ratio) │ wakatime s (ratio) │ writes │ project   │ language    │
├───┼─────────────────────┼──────────┼────────────┼─────────────────────┼────────────────────┼────────┼───────────┼─────────────┤
│ 2 │ 2023-11-14 12:47:00 │ 30.000   │ 2          │ 30.000 (1.00)       │ 30.000 (1.00)      │ 1.00   │ demo 100% │ Python 100% │
│ 1 │ 2023-11-14 09:27:00 │ 1200.000 │ 3          │ 240.000 (0.20)      │ 1200.000 (1.00)    │ 0.33   │ demo 100% │ Python 100% │
│ 0 │ 2023-11-14 09:00:00 │ 420.000  │ 6          │ 240.000 (0.57)      │ 420.000 (1.00)     │ 1.00   │ demo 100% │ Python 100% │
└───┴─────────────────────┴──────────┴────────────┴─────────────────────┴────────────────────┴────────┴───────────┴─────────────┘
┌───────────────────────────┬───────────┬───────────────────┬────────────────────┬──────────┐
│ engine                    │ timeout s │ inside sessions s │ between sessions s │ total s  │
├───────────────────────────┼───────────┼───────────────────┼────────────────────┼──────────┤
│ hackatime (reference-sql) │ 120       │ 510.000           │ 240.000            │ 750.000  │
│ wakatime (documented)     │ 900       │ 1650.000          │ 0.000              │ 1650.000 │
└───────────────────────────┴───────────┴───────────────────┴────────────────────┴──────────┘
s (ratio): what the engine credits for the gaps inside the session, and that over wall s.
Between sessions is the credit of the gap into each session's first heartbeat.
A ratio of - is a session of one instant. writes is the share of heartbeats that write,
among those that say. project and language: the most common value, and how many others.
```

The newest session is first. The day's gaps are 30, 30, 30, 300, 30, 1,200, 600, 600, 10,800 and 30 s. Only the 1,200 s and the 10,800 s gaps are above 900 s, so there are three sessions.

- **Session 0** (09:00:00 to 09:07:00, 6 heartbeats, 420 s). Hackatime credits 30 + 30 + 30 + 120 + 30 = 240 s: the 300 s gap is cut to the 120 s timeout. Ratio 240 / 420 = 0.57. WakaTime credits every gap, because 300 s is within its 900 s timeout: 420 s, ratio 1.00.
- **Session 1** (09:27:00 to 09:47:00, 3 heartbeats, 1,200 s). Two gaps of 600 s. Hackatime cuts each to 120 s, so 240 s and a ratio of 0.20: four fifths of this stint's wall time earns nothing under Hackatime. WakaTime credits both gaps whole.
- **Between sessions.** The gaps of 1,200 s and 10,800 s are between sessions. Hackatime still credits 120 s for each (240 s), WakaTime credits nothing for a gap past its timeout. Hackatime's total is 510 + 240 = 750 s and WakaTime's 1,650 + 0, the numbers of the table in durations.md.

## Why the threshold matters

At a threshold of 120 s, Hackatime's own cap, no gap inside a session can be above the cap, so the ratio says nothing:

```text
$ heartline sessions --engine hackatime --threshold 120
subject demo, a session ends after 120 s without a heartbeat
┌───┬─────────────────────┬────────┬────────────┬─────────────────────┬────────┬───────────┬─────────────┐
│ # │ start (UTC)         │ wall s │ heartbeats │ hackatime s (ratio) │ writes │ project   │ language    │
├───┼─────────────────────┼────────┼────────────┼─────────────────────┼────────┼───────────┼─────────────┤
│ 5 │ 2023-11-14 12:47:00 │ 30.000 │ 2          │ 30.000 (1.00)       │ 1.00   │ demo 100% │ Python 100% │
│ 4 │ 2023-11-14 09:47:00 │ 0.000  │ 1          │ 0.000 (-)           │ 0.00   │ demo 100% │ Python 100% │
│ 3 │ 2023-11-14 09:37:00 │ 0.000  │ 1          │ 0.000 (-)           │ 0.00   │ demo 100% │ Python 100% │
│ 2 │ 2023-11-14 09:27:00 │ 0.000  │ 1          │ 0.000 (-)           │ 1.00   │ demo 100% │ Python 100% │
│ 1 │ 2023-11-14 09:06:30 │ 30.000 │ 2          │ 30.000 (1.00)       │ 1.00   │ demo 100% │ Python 100% │
│ 0 │ 2023-11-14 09:00:00 │ 90.000 │ 4          │ 90.000 (1.00)       │ 1.00   │ demo 100% │ Python 100% │
└───┴─────────────────────┴────────┴────────────┴─────────────────────┴────────┴───────────┴─────────────┘
┌───────────────────────────┬───────────┬───────────────────┬────────────────────┬─────────┐
│ engine                    │ timeout s │ inside sessions s │ between sessions s │ total s │
├───────────────────────────┼───────────┼───────────────────┼────────────────────┼─────────┤
│ hackatime (reference-sql) │ 120       │ 150.000           │ 600.000            │ 750.000 │
└───────────────────────────┴───────────┴───────────────────┴────────────────────┴─────────┘
s (ratio): what the engine credits for the gaps inside the session, and that over wall s.
Between sessions is the credit of the gap into each session's first heartbeat.
A ratio of - is a session of one instant. writes is the share of heartbeats that write,
among those that say. project and language: the most common value, and how many others.
```

The same day is six sessions, three of them one instant, every ratio is 1.00 or `-`, and 600 of the 750 credited seconds are between sessions. The gaps that make Hackatime and WakaTime disagree (300, 600, 600 s) are all outside the sessions. That is why the default is 15 minutes, which is WakaTime's default timeout: with a threshold equal to a timeout, the credit WakaTime gives inside a session is its whole wall time.

## Options

| Option | Meaning |
|---|---|
| `--threshold SECONDS` | The silence that ends a session. Default 900. |
| `--engine NAME` | An engine to credit with; repeat for more. All of them when left out. |
| `--timeout SECONDS` | One timeout for every engine. Each engine's own when left out. |
| `--scope`, `--since`, `--until` | Which heartbeats count, as for `durations`. A date or a time with no offset in `--since` and `--until` is read in `--tz`. |
| `--tz ZONE` | The zone the start times are shown in. It is also where the Wakapi engine cuts at local midnight. |
| `--min-seconds SECONDS` | Leave out sessions with less wall time than this. The totals still cover every session. |
| `--limit N` | Sessions shown in the table, the newest first. `--json` is not limited. |
| `--json` | Every session with every number: epoch `start` and `end`, per engine credit and ratio, and the full project and language mix. |
| `--subject`, `--db` | As for the other commands. |

## What this does not show

- **The threshold is argued, not tuned.** No real export was available. Change it with `--threshold` and read decisions.md before trusting 15 minutes on real data.
- **A session is time only.** A change of project or file does not end one. The mix columns show it instead.
- **`writes` is a share of heartbeats, not of time,** and depends on the source sending `is_write`. A source that never sends it shows `-`.
- **Credit inside a session is the credit of gaps between its own heartbeats.** An engine that skips heartbeats (Wakapi drops AI-coding app heartbeats before measuring) can measure a gap across a heartbeat that the session still contains; the numbers stay consistent with the engine's own credit table, and no more than that is claimed.
