# Flags

A flag is **evidence for a human reviewer, never a verdict**. Each of the fourteen flags looks for one
pattern in the heartbeats and reports the rows that show it, next to the **innocent explanations**: the
ordinary things that produce the same pattern. heartline does not decide that anything is wrong, and
a flag that fires does not mean it is.

## Run them

On the `demo` subject from [Import data](import.md), the person who codes in the day, nothing is flagged:

```text
$ heartline flags --subject demo --flag metronomic_cadence --flag ai_coding_only_time
subject demo, 2 flags checked, none with evidence
Flags are evidence for a human reviewer, not verdicts.
┌─────────────────────┬──────────┬──────────────────────────────────────────────────────────────────────────────────────────────┐
│ flag                │ evidence │ what the evidence shows                                                                      │
├─────────────────────┼──────────┼──────────────────────────────────────────────────────────────────────────────────────────────┤
│ metronomic_cadence  │ 0        │ Sessions with many gaps between heartbeats that are almost all the same length, with the     │
│                     │          │ number of gaps, their mean and their spread.                                                 │
│ ai_coding_only_time │ 0        │ Sessions in which at least the given share of the credited time, counted as Hackatime counts │
│                     │          │ it, comes from heartbeats in the ai coding category.                                         │
└─────────────────────┴──────────┴──────────────────────────────────────────────────────────────────────────────────────────────┘
```

To see one fire, generate a different kind of data. The `autonomous` profile makes an agent run that
works for hours on end, prompted once and answering itself in between, and every heartbeat it writes is
`ai coding`. Like all generated data it is made up, and says so:

```text
$ heartline synth --profile autonomous --days 3 --out auto.json
$ heartline import auto.json --subject bot
```

```text
$ heartline flags --subject bot --flag ai_coding_only_time
subject bot, 1 flag checked, 1 with evidence
Flags are evidence for a human reviewer, not verdicts.
┌─────────────────────┬──────────┬──────────────────────────────────────────────────────────────────────────────────────────────┐
│ flag                │ evidence │ what the evidence shows                                                                      │
├─────────────────────┼──────────┼──────────────────────────────────────────────────────────────────────────────────────────────┤
│ ai_coding_only_time │ 9        │ Sessions in which at least the given share of the credited time, counted as Hackatime counts │
│                     │          │ it, comes from heartbeats in the ai coding category.                                         │
└─────────────────────┴──────────┴──────────────────────────────────────────────────────────────────────────────────────────────┘
ai_coding_only_time: 9 evidence rows (cap_s=120, min_credited_s=600, min_share=1)
could also be: An agent run is ai coding whether or not a person was prompting, watching or
reviewing it, so this says only that no editor heartbeat carries the session's time.
┌─────────────────────┬───────┬───────────────────────────────────────────────────────────────────────────────┐
│ time                │ value │ detail                                                                        │
├─────────────────────┼───────┼───────────────────────────────────────────────────────────────────────────────┤
│ 2024-01-01 00:34:46 │ 1     │ 12066 of 12066 credited seconds (100.0 percent) are from ai coding heartbeats │
│ 2024-01-01 04:14:53 │ 1     │ 43115 of 43115 credited seconds (100.0 percent) are from ai coding heartbeats │
│ 2024-01-01 17:11:40 │ 1     │ 22735 of 22735 credited seconds (100.0 percent) are from ai coding heartbeats │
│ 2024-01-02 01:30:48 │ 1     │ 24867 of 24867 credited seconds (100.0 percent) are from ai coding heartbeats │
│ 2024-01-02 09:06:23 │ 1     │ 10008 of 10008 credited seconds (100.0 percent) are from ai coding heartbeats │
└─────────────────────┴───────┴───────────────────────────────────────────────────────────────────────────────┘
and 4 more, see --limit
```

The first table has a row per flag: how many rows of evidence it found and what it looks for. For a flag
that found some, the command goes on to print the settings it used, **what else could explain it**
(`could also be:`), and the first rows of the evidence, each with a time, a value and a detail
(`--limit N` says how many). `--markdown` prints the same as a report that can be pasted into a review:

```text
$ heartline flags --subject bot --flag ai_coding_only_time --markdown --limit 2
# Flag report

Flags are evidence for a human reviewer, not verdicts.

- subject: `bot`
- scope: `all`
- window: all heartbeats
- session threshold: 900 s
- time zone: UTC

## Summary

| flag | evidence rows |
|---|---|
| `ai_coding_only_time` | 9 |

## `ai_coding_only_time`: 9 evidence rows

Sessions in which at least the given share of the credited time, counted as Hackatime counts it, comes from heartbeats in the ai coding category.

Could also be: An agent run is ai coding whether or not a person was prompting, watching or reviewing it, so this says only that no editor heartbeat carries the session's time.

Thresholds used:

- `cap_s` = 120 (default)
- `min_credited_s` = 600 (default)
- `min_share` = 1 (default)

| time | value | detail |
|---|---|---|
| 2024-01-01 00:34:46 | 1 | 12066 of 12066 credited seconds (100.0 percent) are from ai coding heartbeats |
| 2024-01-01 04:14:53 | 1 | 43115 of 43115 credited seconds (100.0 percent) are from ai coding heartbeats |

and 7 more, not shown
```

Here the flag says that **9 sessions** had all of their credited time from `ai coding` heartbeats, and
the caveat beside it says what that does not show: an agent run is `ai coding` whether or not a person
was prompting, watching or reviewing it. That is the shape of every flag: a measurement, and the reason
it might mean nothing.

## The fourteen flags

| flag | what it looks for |
|---|---|
| `future_time` | heartbeats dated after the server received them |
| `late_arrival` | heartbeats received more than a day after their time |
| `whole_second_times` | whole-second times in a source whose heartbeats normally have fractions |
| `metronomic_cadence` | sessions whose gaps are all almost the same length |
| `gaps_just_above_cap` | sessions where many gaps are just over Hackatime's 120 s cap |
| `continuous_coverage` | a session of a day or more with no pause |
| `prompts_without_edits` | sessions with several prompts and no recorded line change |
| `write_ratio_extreme` | sessions where almost none, or almost all, heartbeats are writes |
| `single_entity_loop` | sessions spent on one file or entity |
| `ai_coding_only_time` | sessions whose credit all comes from `ai coding` heartbeats (a *context* flag, below) |
| `sparse_prompts` | one Claude session with at least half an hour of credit and at most two prompts for each credited hour |
| `unbroken_agent_session` | a session of six hours or more with no pause and no heartbeat an editor filled in |
| `round_the_clock_days` | a local day in which heartbeats no editor filled in fall in 22 of the 24 clock hours |
| `agent_tool_only` | sessions in which every heartbeat arrived a minute or more late and no editor filled in a field (a *context* flag) |

A flag has a **role**. Most are `evidence`: a sign that nobody was attending, which still has an innocent explanation beside it. **`ai_coding_only_time` and `agent_tool_only` are `context`**: they say which tool sent the rows, and a person who prompts the same tool by hand looks the same, so they are never a sign of anything alone. `--json` has the role of each flag.

[flags.md](../flags.md) has each one's exact rule, its default thresholds and its caveat. The defaults
are judgement: no real data was available to measure them against, and that page says so.

## Changing the thresholds

`--threshold S` sets the session threshold (900 s by default). The other settings live in a TOML file
that `--config FILE` names, or `./heartline.toml` when it exists:

```toml
[sessions]
threshold_s = 600

[flags.ai_coding_only_time]
min_credited_s = 1800
```

The report says which settings differ from the defaults, so a reviewer who reads it knows what was
asked. An unknown section, key or a value that is not a number is an error that names the file.

## For a report

`--markdown` writes the report as Markdown that does not change between runs (it has no clock and no
version), so two reviewers running it on the same data get the same text, and `--json` writes the same
content as JSON.

Next: [features for a detector](features.md).
