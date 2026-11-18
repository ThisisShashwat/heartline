# Flags

A flag is a question put to a subject's heartbeats whose answer is a list of rows a reviewer can look at. It reports what is in the data, and it never says what a person did.

Flags are evidence for a human reviewer, not verdicts.

Every flag therefore carries two sentences: what its evidence shows, and what else could explain the same rows (`could also be`). A word that judges (`misreporting`, `fake`, `proves` and a few more, `VERDICT_WORDS` in `flags/registry.py`) in either sentence is refused when the flag is built, and a test builds every registered flag.

## What a flag is

`flags/registry.py` defines it as `Flag(id, description, caveat, params, sql)`:

- `id`: lower case letters, digits and `_`.
- `description` and `caveat`: one sentence each.
- `params`: numbers the flag compares with, each with a default, a range and a sentence saying what it means and why the default. A value outside the range, or for a parameter the flag does not have, is an error.
- `sql`: a template. `{rows}` is the input and `{name}` the value of the parameter `name`. The query returns the evidence, one row each: `seq`, `start_time`, `end_time`, `value` (the number that put the row over the line) and `detail` (what was seen, with the figures in it). A heartbeat is evidence with `start_time` equal to `end_time`.

The input, `flags/evaluate.py` `flag_rows`, is the subject's heartbeats that the `--scope` and the window leave, with every stored column and `imported_at_s`, the epoch seconds of the import that brought the row in. `heartline flags` prints each flag's evidence count over all the rows and the first `--limit` rows in time order.

The defaults are **not calibrated against real data**: no real export has been available (backlog T034b). They are stated with a reason in the table and are a place to start. A reviewer who changes one is changing what counts as evidence, not correcting it.

## The flags

The table is the registry's own text, and a test fails when the two differ.

<!-- flags:start -->
| flag | what the evidence shows | could also be | parameters |
|---|---|---|---|
| `future_time` | Heartbeats whose time is later than the moment they were received: created_at when the row has one, else the moment the file that holds it was imported. | A device clock set ahead, or a local time sent as if it were UTC, does the same, so look at whether the excess is a round number of hours (a zone) or arbitrary. | `tolerance_s` = 300: How far a time may run ahead of its reference before it counts, 5 minutes, because a clock that is a little off is ordinary. |
| `late_arrival` | Heartbeats the server received long after their own time, with how long and in which category. | wakatime-cli's offline queue and its AI sync both send heartbeats late by design (docs/claude-parser-rules.md section 12.1), so lateness alone shows nothing; what matters is how it is spread over the data. | `min_lag_s` = 86400: The smallest lag that counts, one day, because shorter lags are common when a machine was offline for a while. |
| `whole_second_times` | Heartbeats with a whole-second time in a source where most heartbeats have a fraction of a second. | A client that sends whole seconds (a script, a plugin that rounds) looks the same; the flag only looks at a source that mostly sends fractions, and the Hackatime export, which always cuts times to whole seconds, never triggers it. | `fraction_share` = 0.9: The share of a source's heartbeats that must have a fraction before the source counts as one that sends them, at least 9 in 10.<br>`min_rows` = 20: The fewest heartbeats a source needs before its share means anything. |
<!-- flags:end -->

### Clock flags (`flags/rules/clock.py`)

- **`future_time`** compares `time` with `created_at`, the moment the server stored the row. Where a source has no `created_at` (the wakatime-cli JSON formats) it compares with the moment the file holding the row was imported, which is later than any honest record in it, so the check can only catch a time that is later than the import itself. The evidence row says which reference it used. Equal to the tolerance is not evidence; it has to be more.
- **`late_arrival`** is the other direction: `created_at` after `time` by more than `min_lag_s`. Evidence rows show the lag in hours and the category, because the two known innocent causes (an offline queue, and the AI sync's rate limit and send limit, `docs/claude-parser-rules.md` 12.1) both send `ai coding` or editor heartbeats late. Whether a lag is plausible depends on how it is distributed, which the rows let a reviewer see and the count does not.
- **`whole_second_times`** is judged per `source_format`. A source counts as one that sends fractions when at least `fraction_share` of its heartbeats have one and it has at least `min_rows` heartbeats; its whole-second heartbeats are then the evidence, and `value` is the source's share. The Hackatime export cuts every time to a whole second (`Time.at(hb.time).iso8601`, `HeartbeatExportJob`), so its share is 0 and it never triggers the flag.

## An example

Six made-up heartbeats in the shape of a Hackatime export (`docs/examples/synthetic-flags.json`, nothing in it is real): the second was stored 630 s before its own time, and the fourth, an `ai coding` heartbeat, was stored two days after it. The export has whole seconds only, so `whole_second_times` has nothing to say.

```text
$ heartline flags
subject demo, 3 flags checked
Flags are evidence for a human reviewer, not verdicts.
┌────────────────────┬──────────┬───────────────────────────────────────────────────────────────────────────────────────────────┐
│ flag               │ evidence │ what the evidence shows                                                                       │
├────────────────────┼──────────┼───────────────────────────────────────────────────────────────────────────────────────────────┤
│ future_time        │ 1        │ Heartbeats whose time is later than the moment they were received: created_at when the row    │
│                    │          │ has one, else the moment the file that holds it was imported.                                 │
│ late_arrival       │ 1        │ Heartbeats the server received long after their own time, with how long and in which          │
│                    │          │ category.                                                                                     │
│ whole_second_times │ 0        │ Heartbeats with a whole-second time in a source where most heartbeats have a fraction of a    │
│                    │          │ second.                                                                                       │
└────────────────────┴──────────┴───────────────────────────────────────────────────────────────────────────────────────────────┘
future_time: 1 evidence row (tolerance_s=300)
could also be: A device clock set ahead, or a local time sent as if it were UTC, does the same, so
look at whether the excess is a round number of hours (a zone) or arbitrary.
┌─────────────────────┬───────┬───────────────────────────────────────────────────────────────┐
│ time                │ value │ detail                                                        │
├─────────────────────┼───────┼───────────────────────────────────────────────────────────────┤
│ 2023-11-14 09:00:30 │ 630   │ time is 630.0 s after created_at, when the server received it │
└─────────────────────┴───────┴───────────────────────────────────────────────────────────────┘
late_arrival: 1 evidence row (min_lag_s=86400)
could also be: wakatime-cli's offline queue and its AI sync both send heartbeats late by design
(docs/claude-parser-rules.md section 12.1), so lateness alone shows nothing; what matters is how it
is spread over the data.
┌─────────────────────┬────────┬──────────────────────────────────────────────────────┐
│ time                │ value  │ detail                                               │
├─────────────────────┼────────┼──────────────────────────────────────────────────────┤
│ 2023-11-14 09:01:30 │ 172801 │ created_at is 48.0 h after time (category ai coding) │
└─────────────────────┴────────┴──────────────────────────────────────────────────────┘
```

Options: `--flag ID` (repeatable), `--scope`, `--since`, `--until`, `--tz` (the zone the times are shown in), `--limit` (evidence rows per flag, 5), `--subject`, `--json`, `--db`. `--json` has the fixed sentence as `note`, and for each flag its description, caveat, the settings used, the full evidence count and the rows shown.

## Adding a flag

Add a `Flag` to a module under `flags/rules/`, list it in that module's `FLAGS`, and register the module in `flags/rules/__init__.py`. Give it a golden that fires and a near miss beside it that does not (the tests of `clock.py` are the pattern: a value one tick either side of each boundary), change a boundary in the SQL and see a test fail before keeping the test, and regenerate the table above.
