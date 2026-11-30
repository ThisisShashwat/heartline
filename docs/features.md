# Features

heartline turns a subject's heartbeats into one row of numbers per session, for a model that tells human-driven AI time from autonomous AI time. This page lists every feature, what it means exactly and what to be careful of. The features are computed in SQL over the sessions of [sessions.md](sessions.md), credited by the engines of [durations.md](durations.md), and the table is registered in `heartline.features.groups`.

```bash
heartline privacy init                                    # once: the salt that keys the pseudonyms
heartline features export features.parquet                # one row per session of the only subject
heartline features export features.parquet --tz Asia/Kolkata --subject me
heartline runs load runs.jsonl
heartline features export labelled.parquet --runs         # inside each saved run, with its label
heartline features export shifted.parquet --shift-weeks 52 --whole-seconds
heartline features export mine.parquet --raw              # as stored: do not share
```

The export is redacted unless `--raw`. The subject becomes a pseudonym (or the `--subject-label`), a run id becomes a pseudonym, and `start_time` and `end_time` follow `--shift-weeks` and `--whole-seconds`; the features, the label and the versions are what they were, and `features.parquet.report.json` beside the file says what was done. **The features are computed from the stored heartbeats**, so the two time options change only those two columns: a shift of whole weeks changes no feature in UTC or a zone with no daylight saving, and a feature that reads the local hour or weekday can move across a daylight saving change. A `--raw` file holds the subject and absolute times and must not be shared. See [architecture.md](architecture.md) section 9.

## The table

Each feature is `(name, version, type, definition, SQL)`. The definition below is the one in the registry, and a test fails if this table and the registry differ. A NULL is never a 0: "no gaps" is a different statement from "gaps of 0", and every definition says when it is NULL.

<!-- features:start -->
| feature | group | type | version | definition |
|---|---|---|---|---|
| `heartbeats` | timing | BIGINT | 1 | The number of heartbeats in the session. |
| `wall_s` | timing | DOUBLE | 1 | The seconds from the session's first heartbeat to its last, 0 for one heartbeat. |
| `credited_s_hackatime` | timing | DOUBLE | 1 | The seconds the hackatime engine credits for the gaps inside the session, at its own default timeout. |
| `credited_s_wakatime` | timing | DOUBLE | 1 | The seconds the wakatime engine credits for the gaps inside the session, at its own default timeout. |
| `credited_s_wakapi` | timing | DOUBLE | 1 | The seconds the wakapi engine credits for the gaps inside the session, at its own default timeout. |
| `credit_ratio_hackatime` | timing | DOUBLE | 1 | The credited seconds under the hackatime engine over the session's wall seconds, NULL for a session that is one instant. |
| `credit_ratio_wakatime` | timing | DOUBLE | 1 | The credited seconds under the wakatime engine over the session's wall seconds, NULL for a session that is one instant. |
| `credit_ratio_wakapi` | timing | DOUBLE | 1 | The credited seconds under the wakapi engine over the session's wall seconds, NULL for a session that is one instant. |
| `gap_p50_s` | timing | DOUBLE | 1 | The 50th percentile of the gaps between the session's heartbeats in seconds, interpolated linearly, NULL for a session of one heartbeat. |
| `gap_p90_s` | timing | DOUBLE | 1 | The 90th percentile of the gaps between the session's heartbeats in seconds, interpolated linearly, NULL for a session of one heartbeat. |
| `gap_p99_s` | timing | DOUBLE | 1 | The 99th percentile of the gaps between the session's heartbeats in seconds, interpolated linearly, NULL for a session of one heartbeat. |
| `gap_cv` | timing | DOUBLE | 1 | The sample standard deviation of the session's gaps over their mean, NULL for fewer than two gaps or when every gap is 0. |
| `capped_gap_fraction` | timing | DOUBLE | 1 | The share of the session's gaps that are at least the Hackatime cap of 120 seconds, NULL for a session of one heartbeat. |
| `rate_per_min` | timing | DOUBLE | 1 | The gaps per minute of wall time, so one heartbeat every 10 seconds is 6, NULL for a session that is one instant. |
| `prompt_count` | prompt | BIGINT | 1 | The number of heartbeats in the session that carry a prompt (a prompt length above 0, a prompt folded into a neighbour counting once), where `prompt_count == 1` is fixed by construction for a agent run launched with one prompt and so separates such runs from prompted ones without saying anything about behaviour. |
| `prompt_length_mean` | prompt | DOUBLE | 1 | The mean prompt length in characters over the session's prompt heartbeats, NULL when it has none. |
| `prompt_length_max` | prompt | BIGINT | 1 | The longest prompt length in characters among the session's prompt heartbeats, NULL when it has none. |
| `first_prompt_offset_s` | prompt | DOUBLE | 1 | The seconds from the session's first heartbeat to its first prompt heartbeat, NULL when it has none. |
| `ai_line_changes_sum` | prompt | BIGINT | 1 | The sum of the lines the AI added or removed over the session's heartbeats, 0 when none of them reports it. |
| `human_line_changes_sum` | prompt | BIGINT | 1 | The sum of the lines a human added or removed over the session's heartbeats, 0 when none of them reports it. |
| `ai_input_tokens_sum` | prompt | BIGINT | 1 | The sum of the input tokens over the session's heartbeats, 0 when none of them reports it. |
| `ai_output_tokens_sum` | prompt | BIGINT | 1 | The sum of the output tokens over the session's heartbeats, 0 when none of them reports it. |
| `write_ratio` | prompt | DOUBLE | 1 | The share of the session's heartbeats that are writes among those that say whether they are one, NULL when none does. |
| `app_heartbeat_ratio` | prompt | DOUBLE | 1 | The share of the session's heartbeats whose type is app, which in a Claude session are the prompts and tool results the relabel found no file for. |
| `agent_sessions` | prompt | BIGINT | 1 | The number of different Claude sessions (`ai_session` values) among the session's heartbeats, 0 when none has one. |
| `prompts_per_credited_hour` | prompt | DOUBLE | 1 | The session's prompt heartbeats over its Hackatime credit in hours, NULL under 60 credited seconds, and per session at the threshold, which joins every Claude session that shares its hours (a Claude session's own rate is what the `sparse_prompts` flag reads). |
| `prompts_per_agent_session` | prompt | DOUBLE | 1 | The prompt heartbeats that have an `ai_session` over the number of Claude sessions among the session's heartbeats, NULL when none has one. |
| `distinct_entities` | entity | BIGINT | 1 | The number of different entities among the session's heartbeats, ignoring those with none. |
| `entity_switches_per_min` | entity | DOUBLE | 1 | The entity switches per minute of the session's wall time, NULL for a session that is one instant. |
| `revisit_rate` | entity | DOUBLE | 1 | The share of the session's entity switches that go to an entity the session had already visited, NULL when it has no switch. |
| `extension_entropy` | entity | DOUBLE | 1 | The Shannon entropy in bits of the file extensions of the session's file heartbeats, 0 for one extension and NULL when none has one. |
| `project_switches` | entity | BIGINT | 1 | The number of times the project changes from one heartbeat of the session to the next, both having one. |
| `start_hour_local` | timeofday | DOUBLE | 1 | The local hour of day at which the session's first heartbeat falls, from 0 up to 24, with the minutes as a fraction. |
| `night_share` | timeofday | DOUBLE | 1 | The share of the session's heartbeats made from 22:00 up to 06:00 local time. |
| `start_weekday_local` | timeofday | BIGINT | 1 | The local day of the week of the session's first heartbeat, 1 for Monday up to 7 for Sunday. |
| `active_hours_fraction` | timeofday | DOUBLE | 1 | The share of the 24 local clock hours in which the session has a heartbeat, so a session that runs round the clock is 1. |
| `lag_min_s` | source | DOUBLE | 1 | The shortest `created_at - time` in seconds among the session's heartbeats that have a `created_at`, NULL when none has one. |
| `lag_median_s` | source | DOUBLE | 1 | The median `created_at - time` in seconds among the session's heartbeats that have a `created_at`, NULL when none has one. |
| `live_heartbeat_share` | source | DOUBLE | 1 | The share of the session's heartbeats with a `created_at` that were stored less than 60 seconds after their own time (one stored before its time counts), NULL when none has a `created_at`. |
| `live_prompt_share` | source | DOUBLE | 1 | The share of the session's prompt heartbeats with a `created_at` that were stored less than 60 seconds after their own time, NULL when none of them has one. |
| `editor_field_share` | source | DOUBLE | 1 | The share of the session's heartbeats that carry a `lineno`, a `cursorpos` or a `human_line_changes`, the fields an editor fills in and an agent plugin does not. |
<!-- features:end -->

## What the numbers are computed over

- **A session** is a maximal run of heartbeats whose gaps are at most 900 s (`--threshold`). The gaps of a session are the gaps between its own heartbeats: the gap into its first heartbeat belongs to no session, so a one-heartbeat session has no gaps and every feature built on them is NULL.
- **Credit** is each engine's own rule at its own default timeout (Hackatime 120 s, WakaTime 900 s, Wakapi 600 s), whatever timeout is asked for elsewhere, so `credited_s_hackatime` is the same quantity in every file. A session's credit is that of the gaps inside it.
- **Local time** is the wall clock in `--tz` (UTC by default), daylight saving included. The same stored heartbeats give different time-of-day features in different zones, on purpose. The start of a session is its first heartbeat in time, which on the night the clocks go back is not the smallest wall clock.
- **A prompt** is a heartbeat whose `ai_prompt_length` is above 0, whatever its type. In a Claude session most prompts are `file` heartbeats, because the relabel puts them on the last file entity and folds neighbours together ([claude-parser-rules.md](claude-parser-rules.md) section 11).
- **A sum of nothing is 0** (line changes, tokens), and **a ratio of nothing is NULL**. A human editor session and an AI session that reported 0 look the same in a sum; `prompt_count` and the NULLs of the prompt features tell them apart.
- **Not summed**: the cached input token count. Hackatime's schema has no column for it, so in observed data it would always be empty.
- **Entity features**: a switch needs both entities known and never crosses a session. `revisit_rate` is over switches, not over heartbeats. The extension is Go's `filepath.Ext` of a `file` entity, in lower case. [decisions.md](decisions.md) has the reasons and the alternatives.
- **`active_hours_fraction`** replaces the "active-span fraction" the plan named and never defined: the share of the 24 clock hours with a heartbeat, which is not a rescaled `wall_s`.

## The columns that are not features

A file has these columns before the features, and a model must not be trained on them:

| column | what it is |
|---|---|
| `subject` | whose heartbeats; identifies a person |
| `session_id` | the session's number within the subject (within the run with `--runs`), from 0 |
| `start_time`, `end_time` | the first and last heartbeat, epoch seconds: absolute times |
| `feature_version` | twelve hex digits over every feature's name, version, type and SQL |
| `heartline_version` | the package that wrote the file |
| `run_id`, `label`, `wakatime_cli` | with `--runs`: the run, its label (`mode` in `runs.jsonl`, `autonomous` here) and the wakatime-cli version of the run |

The Parquet file's own metadata repeats `feature_version` and `heartline_version`, and has the session threshold, the zone, the scope and the name, version, type and definition of every feature, so a model can say what it learned from without this repository.

## Runs, labels and the split

With `--runs` the features are computed **inside each saved run's window**, so a session never crosses from one run into the next (workers start one after another, and the whole subject at once would join back-to-back runs into one long session with no one label). A run owns `[start, end)`: its end event, or for a run with none the start of the next run, or no end for the last. Heartbeats in no window are left out. `ai_session` is not used to join: whether it equals the run's session id is unmeasured until a real Hackatime export of a run window exists (architecture.md section 10).

`heartline.features.split.split_runs(labels, test_fraction, seed)` splits **by run**, never by session, because sessions of one run are not independent: they share the task, the model, the day and the wakatime-cli version. It is stratified by label (each kind of run is on both sides when it has two runs or more), deterministic (runs are ordered by a hash of the seed and the run id, so the order they come in does not matter), and a label with a single run trains.

### The label of a subject

`features.labels` (above) gives a **session** the run it belongs to. A cohort has one subject for each person or agent, so what it needs is the label of a **subject**: `heartline.features.subject_labels.subject_labels(con, csv=None)` returns one label for every subject that has heartbeats, in name order, from the first of these that has one:

1. **A CSV** with the header `subject,label` and a row for each subject it labels (`--labels FILE` on the cohort commands, from T080). A spreadsheet's file reads as it is: a byte order mark, Windows line endings, spaces round a cell, a quoted cell with a comma in it, and blank lines which are no row. A subject the file does not list is left to the next source.
2. **The `synthetic` entry of a file's header**, which `heartline synth` writes and `heartline import` keeps in `imports.meta`. Its `label` is the profile's: `human`, `autonomous` or `human-prompted` (the label a run's `mode` would carry). A header with no label, or an empty one, labels nothing.
3. **None.** The label is NULL. It is never guessed from the subject's name or from how it behaves, because a label that a detector is trained or scored against has to be a fact somebody wrote down.

Everything below is an error that stops the read and says where, because a wrong label is worse than none:

- a CSV that cannot be read (missing, a folder, not UTF-8), has no header or a first line that is not `subject,label`, or has a row that is not two cells or a quote that never closes (the error names the line);
- a row whose subject is empty, whose label is empty, whose subject has no heartbeats in the database (the typo that would otherwise label nothing and say so nowhere), or whose subject was listed already (it names both lines);
- a CSV and a header that give the same subject different labels, and two imports of one subject whose headers give different labels. Two answers about one subject mean one of them is wrong and nothing here can say which; the same label from both is fine.

The two kinds of label are not mixed in one table: a session table from `features export --runs` carries the run's `label` and `run_id`, and a cohort table (T078) carries the subject's label.

## Leakage guards

`run_id`, `ai_session`, `subject` and absolute times are never features. Tests check it three ways: no feature is named like one of them or like a label column, no feature's SQL reads an identifying column, and shifting every heartbeat by four whole weeks leaves every feature value unchanged, which a feature that exposes an absolute time cannot survive (the guard is tested on one that does). A split by run is tested by Hypothesis never to put one run on both sides.

**`prompt_count == 1` is fixed by construction.** An autonomous agent run is launched with one prompt, so a count of 1 separates its sessions from prompted ones trivially. The feature stays in the table with this warning, and the detector author decides what to do with it.

## Which features a model reads

The detector baseline (`heartline.detect`, backlog T084 to T089) reads **every feature but the ones below**, which the default set leaves out because a session's value says how the run was set up or where the person lives and not how the work went. `--features all` puts them back and an ablation drops any one more by name. The table is the constant `heartline.detect.models.EXCLUDED` and a test fails when the two differ.

<!-- excluded:start -->
| feature | why it is left out |
|---|---|
| `start_hour_local` | time of day is a proxy for where a person lives, and a detector that keys on night hours flags students in other time zones |
| `night_share` | time of day is a proxy for where a person lives, and a detector that keys on night hours flags students in other time zones |
| `start_weekday_local` | time of day is a proxy for where a person lives, and a detector that keys on night hours flags students in other time zones |
| `active_hours_fraction` | time of day is a proxy for where a person lives, and a detector that keys on night hours flags students in other time zones |
| `prompt_count` | a worker launched with one prompt has a count of 1 by construction |
| `first_prompt_offset_s` | a worker launched with one prompt has its prompt in the first heartbeat |
| `ai_line_changes_sum` | a worker's own setup fixes it: the model, the plugin and the prompt decide what is reported, and so the lines the AI changed |
| `human_line_changes_sum` | a worker's own setup fixes it: the model, the plugin and the prompt decide what is reported, and so the lines a human changed |
| `ai_input_tokens_sum` | a worker's own setup fixes it: the model, the plugin and the prompt decide what is reported, and so the input tokens |
| `ai_output_tokens_sum` | a worker's own setup fixes it: the model, the plugin and the prompt decide what is reported, and so the output tokens |
| `lag_min_s` | added in phase 3 and left out by T115: it says which tool sent the rows, and a person prompting the same tool looks the same; a model fitted on invented data that reads it scores the real account's ordinary Claude Code work as more autonomous and tells the agent fleet from it less well (docs/signals.md), so the `source_features` check reports what it would add |
| `lag_median_s` | added in phase 3 and left out by T115: it says which tool sent the rows, and a person prompting the same tool looks the same; a model fitted on invented data that reads it scores the real account's ordinary Claude Code work as more autonomous and tells the agent fleet from it less well (docs/signals.md), so the `source_features` check reports what it would add |
| `live_heartbeat_share` | added in phase 3 and left out by T115: it says which tool sent the rows, and a person prompting the same tool looks the same; a model fitted on invented data that reads it scores the real account's ordinary Claude Code work as more autonomous and tells the agent fleet from it less well (docs/signals.md), so the `source_features` check reports what it would add |
| `live_prompt_share` | added in phase 3 and left out by T115: it says which tool sent the rows, and a person prompting the same tool looks the same; a model fitted on invented data that reads it scores the real account's ordinary Claude Code work as more autonomous and tells the agent fleet from it less well (docs/signals.md), so the `source_features` check reports what it would add |
| `editor_field_share` | added in phase 3 and left out by T115: it says which tool sent the rows, and a person prompting the same tool looks the same; a model fitted on invented data that reads it scores the real account's ordinary Claude Code work as more autonomous and tells the agent fleet from it less well (docs/signals.md), so the `source_features` check reports what it would add |
| `agent_sessions` | added in phase 3 and left out by T115: per session at 900 s it counts the workers an scheduler relaunched in a row, which is how this agent fleet launches them, and the autonomous side of the labelled data is this agent fleet, so a model that read it would learn the agent fleet |
<!-- excluded:end -->

Phase 3 added eight features (five source features and three about prompts per Claude session) and T115 decided each: it is in the table above, with the reason it is left out, or in this one, with the reason it is read, and never in both. The default set reads these two of them:

<!-- read:start -->
| feature | why it is read |
|---|---|
| `prompts_per_credited_hour` | added in phase 3 and read from T115: how often someone prompts is behaviour and not setup; per session at 900 s it joins every Claude session that shares the hours, so a Claude session's own rate is what the `sparse_prompts` flag reads |
| `prompts_per_agent_session` | added in phase 3 and read from T115: how often someone prompts is behaviour and not setup; per session at 900 s it joins every Claude session that shares the hours, so a Claude session's own rate is what the `sparse_prompts` flag reads |
<!-- read:end -->

A model is a JSON file read without scikit-learn, and a missing feature is never a 0 in it: it becomes the median of the rows the model was fitted on, and a feature that was ever missing in them has a column that says so. A model refuses a table whose feature versions or fingerprint differ from its own.

## What is not verified

- Every definition is checked on sessions worked out by hand, not on real data. A real Hackatime export of a run window would show whether the prompt features see what the transcripts say they should (backlog T034b).
- The 900 s session threshold is a decision, not a measurement ([decisions.md](decisions.md)).
