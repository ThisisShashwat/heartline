# The cohort table

When you hold many subjects (the people in a program, or the profiles of a labelled sample), a
reviewer asks which of them to look at first and a model builder asks how they differ. The cohort
table answers with **one row per subject**: how much of it there is, what each engine credits for
it, how its sessions look (the median and the 90th percentile of every feature) and where each flag
found evidence. It is the per-subject builders side by side and nothing else: every value equals
what `heartline durations`, `heartline sessions`, the feature table and `heartline flags` give for
that subject alone, and a test holds each one to that.

The code is `heartline.cohort` (`build_cohort_table`, `render_json`, `write_parquet`). The command
that prints it, the outlier view and the flag evidence table come with T079 and T080.

## What is in a row

Every subject that has heartbeats is a row, in name order. A subject the scope and the window leave
nothing of has a row of zeros and NULLs, never a missing one, and a cohort of one is a table of one
row. The table does not depend on the order the subjects were imported in (a Hypothesis test
shuffles them).

Everything is computed over the heartbeats the scope (`--scope`) and the window (`--since` and
`--until`) leave, the way the engines, the sessionizer and the flags narrow them.

<!-- columns:start -->
| column | type | definition |
|---|---|---|
| `subject` | VARCHAR | The subject, as it was imported. |
| `label` | VARCHAR | What labels the subject (CSV or file header), NULL when nothing does. |
| `heartbeats` | BIGINT | The heartbeats the scope and the window leave. |
| `first_time` | DOUBLE | Epoch seconds of the first of them, NULL when there are none. |
| `last_time` | DOUBLE | Epoch seconds of the last of them, NULL when there are none. |
| `active_days` | BIGINT | The calendar days in the time zone asked for on which at least one of them falls. |
| `sessions` | BIGINT | The sessions they make at the threshold asked for. |
| `credited_s_hackatime` | DOUBLE | The seconds the hackatime engine credits for all of the heartbeats, the gaps between sessions included. |
| `credited_s_wakatime` | DOUBLE | The seconds the wakatime engine credits for all of the heartbeats, the gaps between sessions included. |
| `credited_s_wakapi` | DOUBLE | The seconds the wakapi engine credits for all of the heartbeats, the gaps between sessions included. |
<!-- columns:end -->

Then, for every feature in [features.md](features.md), two columns: `<feature>_p50` and
`<feature>_p90`, the median and the 90th percentile of the feature over the subject's sessions. A
session whose value is NULL is left out of that feature's percentile, and a subject with no session
with a value has NULL. The percentile is the linear interpolation between the closest ranks (DuckDB's
`quantile_cont`, the same as numpy's default). A name is a feature name and a suffix, so
`gap_p50_s_p90` is the 90th percentile over sessions of each session's median gap.

Then, for every flag in [flags.md](flags.md), two columns:

<!-- flags:start -->
| column | type | definition |
|---|---|---|
| `flag_<id>_sessions` | BIGINT | The sessions that have at least one piece of evidence of the flag. |
| `flag_<id>_credited_s` | DOUBLE | The seconds the hackatime engine credits inside those sessions. |
<!-- flags:end -->

**No column combines two flags**, and there is no score or rank: a flag is evidence with innocent
explanations beside it (see [flags.md](flags.md)), and a sum over flags would turn ten different
questions into a number that reads like a verdict. A test fails for a column whose name or
definition names two flags.

## Decisions

- **`active_days` is the number of local calendar days with at least one heartbeat**, in the zone
  of `--tz` (UTC by default). `heartline days` counts something else, the days that reach 900 s of
  credit, and the two should not be confused: a day of one stray heartbeat is an active day here
  and not there. The name says "active" and the definition says what it counts.
- **Credit follows the options and the features do not.** `credited_s_<engine>` is the engine's
  total at the timeout you ask for (each engine's own without one), like `heartline durations`,
  and it includes the gaps between sessions. The feature columns ignore a timeout and use each
  engine's own default, as the feature table does (features.md), so `credited_s_hackatime_p50` is
  the same quantity in every file and `credited_s_hackatime` may differ from the sum of the
  sessions' credit.
- **A flag's sessions are found by the evidence's `seq`.** Every piece of evidence is a heartbeat's
  `seq` or, for evidence about a stretch of time, the first heartbeat's, so it falls in exactly one
  session. A session counts once however many pieces of evidence it has.
- **The seconds a flag's sessions cover are Hackatime's**, the credit inside those sessions
  (`sessions.metrics.session_credit`, the same number `heartline sessions` shows). Hackatime is the
  engine whose hours are paid in the program heartline was built for; the other two engines'
  totals are in their own columns.
- **Every registered feature is a column pair.** The table has about 95 columns by default and a
  caller can pass fewer features. Dropping a feature is a decision a reader of the table cannot
  see, so none is dropped by default. The detector's smaller default set (T085) is its own.

## What it is not

- It is raw. The `subject` column holds the names the database holds, so a cohort file must not be
  shared as it is, like a feature export without `--redact`.
- A median over sessions says nothing about the time of day, the person's setup or why a value is
  what it is. A table of ten subjects is ten numbers per column and no more.
