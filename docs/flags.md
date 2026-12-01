# Flags

A flag is a question put to a subject's heartbeats whose answer is a list of rows a reviewer can look at. It reports what is in the data, and it never says what a person did.

Flags are evidence for a human reviewer, not verdicts.

Every flag therefore carries two sentences: what its evidence shows, and what else could explain the same rows (`could also be`). A word that judges (`misreporting`, `fake`, `proves` and a few more, `VERDICT_WORDS` in `flags/registry.py`) in either sentence is refused when the flag is built, and a test builds every registered flag.

## What a flag is

`flags/registry.py` defines it as `Flag(id, description, caveat, params, sql)` and a few keyword fields (`sessions`, `local_time`, `role`, `unit`, `look_next`):

- `id`: lower case letters, digits and `_`.
- `description` and `caveat`: one sentence each.
- `unit` and `look_next`: what one piece of evidence is about and where to look next (below, "Where a flag's evidence points, and what to look at next").
- `params`: numbers the flag compares with, each with a default, a range and a sentence saying what it means and why the default. A value outside the range, or for a parameter the flag does not have, is an error.
- `role`: `evidence` or `context` (below, "Source flags and the role of a flag").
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
| `metronomic_cadence` | Sessions with many gaps between heartbeats that are almost all the same length, with the number of gaps, their mean and their spread. | A plugin that throttles itself to a fixed interval while someone types in one file is just as regular, so this tells sessions apart by their shape and says nothing about who was typing. | `min_gaps` = 30: The fewest gaps a session needs, so that a short run of similar gaps is not a pattern.<br>`max_cv` = 0.1: The largest ratio of the gaps' standard deviation to their mean that counts as regular, one tenth. |
| `gaps_just_above_cap` | Sessions where many gaps are only a little longer than the Hackatime cap, so Hackatime credits the cap for each of them and nothing for the rest of the gap. | A sender that waits a fixed interval and then adds a little delay (a throttle, a timer) makes these gaps whoever is working, and a gap just under the cap would have been credited in full. | `cap_s` = 120: The gap above which a heartbeat's credit is cut, Hackatime's 120 seconds.<br>`margin_s` = 10: How far above the cap a gap may be and still count as just above it.<br>`min_count` = 10: The fewest such gaps a session needs.<br>`min_share` = 0.5: The share of the session's gaps that must be such gaps, a half. |
| `continuous_coverage` | Sessions that last a day or more with no break longer than the session threshold, so heartbeats cover the clock without a pause. | Anything that keeps sending heartbeats while nobody is at the keyboard (a long build, an agent run, an editor left open) covers the clock the same way. | `min_hours` = 24: The shortest span that counts, one day. |
| `prompts_without_edits` | Sessions with several prompts to an AI tool and no heartbeat that records a line change. | A session spent asking questions, planning or reading code has prompts and no edits, and a source that does not record line changes shows none whatever was done. | `min_prompts` = 5: The fewest prompts a session needs, so that a single question is not a pattern. |
| `write_ratio_extreme` | Sessions in which almost none, or almost all, of the heartbeats that say whether they are writes are writes. | A session that only reads files has no writes and one that only saves generated files has nothing else, and a heartbeat with no is_write field says nothing and is not counted. | `min_heartbeats` = 30: The fewest heartbeats that say, so that a short session cannot be extreme by chance.<br>`low_share` = 0.02: A session whose share of writes is at most this counts, two in a hundred.<br>`high_share` = 0.98: A session whose share of writes is at least this counts, 98 in a hundred. |
| `single_entity_loop` | Sessions in which at least the given share of the heartbeats that name an entity name the same one, with that entity. | Working in one file for a long stretch does the same; the rule measures how concentrated a session is and not what happened in it. | `min_heartbeats` = 50: The fewest heartbeats with an entity a session needs.<br>`min_share` = 1: The share of those heartbeats on the most common entity, all of them by default. |
| `ai_coding_only_time` | Sessions in which at least the given share of the credited time, counted as Hackatime counts it, comes from heartbeats in the ai coding category. | An agent run is ai coding whether or not a person was prompting, watching or reviewing it, so this says only that no editor heartbeat carries the session's time. | `cap_s` = 120: The longest gap credited in full, Hackatime's 120 seconds.<br>`min_credited_s` = 600: The fewest credited seconds a session needs, ten minutes.<br>`min_share` = 1: The share of the credited seconds that must come from ai coding heartbeats, all of them by default. |
| `sparse_prompts` | Claude sessions (the heartbeats that share an ai_session) with at least the given credited time in which the prompts come no more often than the given rate per credited hour, with the prompts, the credited minutes and the rate. | One large task given to an agent that then runs for an hour, plan mode and a long refactor look the same, and a source that reports no prompt at all looks like a session that had none, so a session needs at least one prompt to count. | `cap_s` = 120: The longest gap credited in full, Hackatime's 120 seconds.<br>`min_credited_s` = 1800: The fewest credited seconds a Claude session needs, half an hour, so that one prompt and a short tool run is not a pattern.<br>`max_per_hour` = 2: The most prompts for each credited hour, one every half hour: a person who drives a session types that often, and one who does not is not driving it. |
| `unbroken_agent_session` | Sessions of several hours with no break longer than the session threshold in which few or none of the heartbeats carry a field that an editor fills in, with the hours, the heartbeats and the share an editor filled in. | A long build, a long task that a person watched from start to finish and a recording left running look the same, and a person can work half a day without a pause of 15 minutes. | `min_hours` = 6: The shortest span that counts, half a working day without a pause of the session threshold.<br>`max_editor_share` = 0: The largest share of the session's heartbeats that an editor filled in, none by default: a session in which an editor spoke is a person's own. |
| `round_the_clock_days` | Local days on which heartbeats that no editor filled in fall in at least the given number of the 24 clock hours, with the hours and the heartbeats. | An all-nighter, a travel day across zones and a recording left running look the same, and a day on which an editor's heartbeats fill the other hours is not counted by this flag. | `min_hours` = 22: The fewest clock hours with a heartbeat that count: a person who sleeps 3 hours covers at most 21. |
| `agent_tool_only` | Sessions in which every heartbeat that has a created_at was stored at least the given time after its own time and none carries a field that an editor fills in, with the shortest lag and the heartbeats. | Every session of a person who prompts Claude Code by hand looks the same, and so does a recording or an import, so this says which tool sent the rows and nothing about whether anyone was attending. | `min_lag_s` = 60: The shortest lag that counts, the minute that wakatime-cli's AI sync waits between two syncs of a session, which an editor's heartbeat does not wait.<br>`min_heartbeats` = 30: The fewest heartbeats a session needs, so that a short run is not a pattern. |
<!-- flags:end -->

## Where a flag's evidence points, and what to look at next

Every flag says what one piece of its evidence is about (`unit`: a heartbeat, a session at the threshold, a Claude session, which is the heartbeats that share an `ai_session`, or a local day), and one sentence about where to look next (`look_next`). The sentence names a column or a view and **never says what to decide**: `flags/registry.py` refuses one that uses a word that judges (`VERDICT_WORDS`) or one that tells a reviewer to pay, refuse, reject, approve, deny or ban (`DECISION_WORDS`). The reviewer's report prints both with the flag, in the group its `role` puts it in (below); `heartline flags --json`, the API and the report carry them as `unit` and `look_next`, optional keys with a default (the `heartbeat` unit and an empty sentence), so `heartline.flags/1` and `heartline.report/1` keep their major versions. The table is the registry's own text, and a test fails when the two differ.

<!-- look:start -->
| flag | role | unit | what to look at next |
|---|---|---|---|
| `future_time` | evidence | heartbeat | Compare `time` with `created_at` on each listed heartbeat: an excess of whole hours points to a zone, and any other excess to a clock. |
| `late_arrival` | evidence | heartbeat | Look at `created_at` and `category` on the listed heartbeats, and at whether the late ones sit on a few days or on every day. |
| `whole_second_times` | evidence | heartbeat | Look at `source_format` and `user_agent` on the listed heartbeats: a client that rounds its times sends whole seconds. |
| `metronomic_cadence` | evidence | session | Open the session and look at the `editor` and `entity` of its heartbeats and at its gaps: a plugin that throttles itself looks regular. |
| `gaps_just_above_cap` | evidence | session | Open the session and look at its gaps and at the `editor` that sent them: a sender that waits a fixed interval makes gaps of one length. |
| `continuous_coverage` | evidence | session | Open the session and look at its longest gap, its `editor` and its `category`: a build or an editor left open covers the clock too. |
| `prompts_without_edits` | evidence | session | Open the session and look at `ai_prompt_length` and `ai_line_changes` on its heartbeats, and at whether its source records line changes at all. |
| `write_ratio_extreme` | evidence | session | Open the session and look at `is_write` and `entity` on its heartbeats: a session that only reads, or only saves, has an extreme ratio. |
| `single_entity_loop` | evidence | session | Open the session and look at the `entity` it names and at `is_write` on its heartbeats: one file for a long stretch does the same. |
| `ai_coding_only_time` | context | session | Open the session and look at the `editor` and the `ai_session` of its heartbeats, and at its prompts for each credited hour. |
| `sparse_prompts` | evidence | Claude session | Open the Claude session (the heartbeats that share an `ai_session`) and look at when its prompts came against its credited minutes: one large task given at the start looks the same. |
| `unbroken_agent_session` | evidence | session | Open the session and look at its `editor` and `category`, at where its gaps fall and at the percent of its heartbeats that an editor filled in: a build or a recording looks the same. |
| `round_the_clock_days` | evidence | day | Open the day and look at the hours it covers in `--tz` and at the `editor` that sent its heartbeats: an all-nighter or a recording looks the same. |
| `agent_tool_only` | context | session | Open the session and look at `created_at` and `editor` on its heartbeats: they say which tool sent the rows, and a person prompting the same tool by hand shows the same. |
<!-- look:end -->

### In the report

The reviewer's report ([guide/report.md](guide/report.md)) splits the flags by role under the heading Flags. **Signs that nobody was attending** are the `evidence` flags: patterns that work with no one at the keyboard can leave in heartbeats, each with its innocent explanations beside it. **What produced these heartbeats** are the `context` flags (`ai_coding_only_time` and `agent_tool_only`): which tool sent the rows, which a person using the same tool shows too, so none of them is a sign of anything alone. Under each flag the report prints what its rows show, the innocent explanations, what to look at next, the settings it ran with and the evidence counted in its unit ("Evidence: 3 sessions"), then the rows. The summary at the top says when no flag has evidence ("shows nothing either way"), when no sign has evidence and only the flags about the tool do (and that a person using the same tool shows the same), and otherwise how many of each group do, never a verdict.

### Clock flags (`flags/rules/clock.py`)

- **`future_time`** compares `time` with `created_at`, the moment the server stored the row. Where a source has no `created_at` (the wakatime-cli JSON formats) it compares with the moment the file holding the row was imported, which is later than any honest record in it, so the check can only catch a time that is later than the import itself. The evidence row says which reference it used. Equal to the tolerance is not evidence; it has to be more.
- **`late_arrival`** is the other direction: `created_at` after `time` by more than `min_lag_s`. Evidence rows show the lag in hours and the category, because the two known innocent causes (an offline queue, and the AI sync's rate limit and send limit, `docs/claude-parser-rules.md` 12.1) both send `ai coding` or editor heartbeats late. Whether a lag is plausible depends on how it is distributed, which the rows let a reviewer see and the count does not.
- **`whole_second_times`** is judged per `source_format`. A source counts as one that sends fractions when at least `fraction_share` of its heartbeats have one and it has at least `min_rows` heartbeats; its whole-second heartbeats are then the evidence, and `value` is the source's share. The Hackatime export cuts every time to a whole second (`Time.at(hb.time).iso8601`, `HeartbeatExportJob`), so its share is 0 and it never triggers the flag.

### Timing flags (`flags/rules/timing.py`)

These set `Flag.sessions`, so their input also has the sessionizer's `session`, `gap_s` and `starts` (`heartline sessions`, [sessions.md](sessions.md)). A session ends at a gap above `--threshold`, 900 s by default. Only the gaps inside a session count: the gap into its first heartbeat is between two sessions. The evidence is the session: `seq` is its first heartbeat's, the times are its first and last heartbeat.

- **`metronomic_cadence`**: a session with at least `min_gaps` gaps whose standard deviation is at most `max_cv` of their mean (the `gap_cv` feature, [features.md](features.md)). A session whose gaps are all 0 s has no mean to speak of and is not evidence. One innocent cause is named in the caveat and is not checked here: a plugin that sends at most one heartbeat per interval while someone keeps typing in one file would look regular; whether the plugins in use do that is not verified in this repository.
- **`gaps_just_above_cap`**: at least `min_count` gaps, and at least `min_share` of the session's gaps, longer than `cap_s` and no longer than `cap_s + margin_s`. The cap is Hackatime's 120 s (`durations`), so each such gap is credited 120 s and the rest is lost; a gap of exactly the cap is not above it and one of exactly `cap_s + margin_s` is in. The rule says nothing about gaps just *under* the cap, which Hackatime credits in full.
- **`continuous_coverage`**: a session spanning at least `min_hours`, by default a day, with no gap above the threshold; the detail gives the longest gap inside it. A heartbeat every 10 minutes for 24 hours is one session at 900 s and 145 sessions at 599 s, which is why `--threshold` is an option here.

### Activity flags (`flags/rules/activity.py`)

These also set `Flag.sessions` and give the session as evidence. Each restates in SQL the meaning of a feature ([features.md](features.md)), because `flags` cannot import `features`. A field a source leaves out is NULL, and a rule never counts a NULL as evidence.

- **`prompts_without_edits`**: at least `min_prompts` heartbeats with `ai_prompt_length` above 0 (a prompt, as `prompt_count` counts it) and no heartbeat with a non-zero `ai_line_changes` or `human_line_changes`. A line change of 0 is not an edit. A source that records no line changes at all cannot tell a session with no edits from one that did not say, and the caveat says so.
- **`write_ratio_extreme`**: of the heartbeats that carry `is_write` (at least `min_heartbeats` of them), the share that are writes is at most `low_share` or at least `high_share` (the `write_ratio` feature). A heartbeat with no `is_write` is left out of both sides of the ratio.
- **`single_entity_loop`**: among the heartbeats with an entity (at least `min_heartbeats`), the share on the most common one is at least `min_share`, which is all of them by default. The detail names the entity; a tie goes to the entity that sorts last, so the same data always names the same one. A heartbeat with no entity is not counted.
- **`ai_coding_only_time`**: the session's credited seconds, counted as Hackatime counts them (each gap inside the session is `min(gap, cap_s)` and goes to the heartbeat that ends it), and the share of them on `ai coding` heartbeats is at least `min_share`. The seconds equal the `hackatime` engine's credit for the session's own gaps (a test compares them), so a session of agent time and nothing else has a share of 1. The agent runs of this repository would all trigger it, which is what it is for, and the caveat says it cannot tell whether a person was involved.

- **`sparse_prompts`** (T105) is about a **Claude session**, not a session at the threshold: the heartbeats that share an `ai_session` (the Claude session id, [export-check.md](export-check.md) section 4), over all the rows the scope and the window leave. Its credit is Hackatime's, counted inside the Claude session's own rows (each gap, cut at `cap_s`, goes to the heartbeat that ends it; the first row has no gap), so two sessions that work in the same minutes are judged apart. The evidence is the Claude session: `seq` is its first heartbeat's, the times its first and last heartbeat, `value` its prompts for each credited hour. A row with no `ai_session` is in no Claude session, and **a session with no prompt at all is not evidence** (a source that reports no prompt looks the same). Why a Claude session and not the session at 900 s: in the author's real export (project `heartline`, [signals.md](signals.md) "Prompts") an scheduler's own interactive Claude session shares the hours of the agent runs, so the 900 s session's rate is 4 to 6.5 prompts an hour against 2.3 to 31 for ordinary work, an overlap; the Claude session separates them (24 of 31 sessions of 15 credited minutes or more in `heartline`, none of 84 in the rest of the account). The default `max_per_hour` is read from that gap and argued as "a prompt at least every half hour of credited work", and `heartline` is the data it was read from. The caveat is the main thing to read: a person who gives an agent one large task and watches it, or lets it run, looks the same.

### Coverage flags (`flags/rules/coverage.py`)

These hold the tool constant by the data's own fields: they count only what no editor filled in, the `lineno`, `cursorpos` and `human_line_changes` that an editor sends and an agent plugin does not.

- **`unbroken_agent_session`** (T106) sets `Flag.sessions`: a session at the threshold that spans at least `min_hours` (6 by default) and in which at most `max_editor_share` of the heartbeats (none by default) carry an editor field. The detail gives the hours, the heartbeats, the longest gap inside and the editor share. **Why a new flag and not a lower default for `continuous_coverage`**, which stays at 24 h: in the author's real export the owner's own editor sessions run to 22.7 h with no pause of 15 minutes (19 of 228 are 8 h or more), so a flag that ignored the tool and caught the agent fleet's 7.0 h session would fire on about 1 in 12 of the owner's editor sessions; among sessions no editor spoke in the longest ordinary one is 7.6 h (a timelapse recording), then 5.3 h (Claude Code). The default of 6 h lies in that gap and `heartline` is the data it was read from ([signals.md](signals.md) "Unbroken sessions"). A session in which one heartbeat in thirty-seven is an editor's is not evidence by default; raise `max_editor_share` to allow a little.

- **`round_the_clock_days`** (T107) has `Flag.local_time`: its rows carry `local_time`, the wall clock of each heartbeat in `--tz` (daylight saving included), and it groups the heartbeats **that no editor filled in** by local day. A day is evidence when those heartbeats fall in at least `min_hours` (22 by default) distinct clock hours; `value` is that number, `seq` the day's first heartbeat. A 25 hour day has 24 distinct wall-clock hours and a 23 hour day has 23, so the count never exceeds 24. It counts **how many** hours are covered and never **which**, so it is no proxy for where a person lives (the time-of-day features stay out of the detector for that reason, [features.md](features.md)). The same rows make other days in another zone (the test says so). **Expect it to find little**: in the author's real export one of `heartline`'s five days is evidence, and among days of rows no editor filled in, one of 174 days of the rest of the account is ([signals.md](signals.md) "Round-the-clock days"); counting editor rows too, 3 of the account's 80 editor days would be.

### Source flags and the role of a flag (`flags/rules/source.py`)

`Flag.role` is `evidence` (the default: a sign that nobody was attending) or `context` (what produced the rows). It is in `--json` and the API as `role` (an optional key, so `heartline.flags/1` keeps its version) and in the report model; the report prints context flags apart from evidence (T117, above), and the cohort page and the dashboard do in T118. **The context flags are `agent_tool_only` and `ai_coding_only_time`**: each says which tool sent the rows, and a person who prompts the same tool by hand looks the same.

- **`agent_tool_only`** (T108) sets `Flag.sessions`: a session of at least `min_heartbeats` (30) heartbeats in which every heartbeat that has a `created_at` was stored at least `min_lag_s` (60 s) after its own time and none carries a `lineno`, a `cursorpos` or a `human_line_changes`. 60 s is the plugin's sync gate ([claude-parser-rules.md](claude-parser-rules.md) section 2); an editor's heartbeat does not wait for it. A source with no `created_at` is never evidence. **Expect it on about half of the ordinary Claude Code sessions of 30 heartbeats or more**: in the author's real export 63 of the other 122 look the same, and so do 54 timelapse sessions ([signals.md](signals.md) "Arrival and editor fields"), which is why it is context and the caveat starts with the person who prompts by hand. The two facts it joins (the lag and the empty editor fields) are two measures of one thing, "an agent plugin and no editor", and are a single flag so that they do not read as two pieces of evidence.

## An example

Six made-up heartbeats in the shape of a Hackatime export (`docs/examples/synthetic-flags.json`, nothing in it is real): the second was stored 630 s before its own time, and the fourth, an `ai coding` heartbeat, was stored two days after it. The export has whole seconds only, so `whole_second_times` has nothing to say. Run with no `--flag`, the command checks every registered flag; the three clock flags are chosen here to keep the example short.

```text
$ heartline flags --flag future_time --flag late_arrival --flag whole_second_times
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

Options: `--flag ID` (repeatable), `--scope`, `--since`, `--until`, `--tz` (the zone the times are shown in), `--limit` (evidence rows per flag, 5), `--threshold` (the gap that ends a session, 900 s), `--config` (a TOML file of thresholds), `--subject`, `--json` and `--markdown` (reports, below), `--db`. `--json` has the fixed sentence as `note`, and for each flag its description, caveat, the settings used, the full evidence count and the rows shown, and `evidence_span`, which is `null` here: the library can narrow the evidence to the time between two instants (`build_flag_report(..., span=(first, last))`, both included, by where the evidence starts), which the dashboard uses to show one session's flags. **A span narrows what is reported and not what is judged**: every flag is still evaluated over all the heartbeats the window leaves, because a flag like `whole_second_times` judges a source by its share over all its rows and would fall under its `min_rows` if only a session's rows were looked at. The Markdown report adds an `- evidence:` line when a span is set.

## Reports and thresholds

`heartline flags --markdown` and `--json` print a report of the whole run: the fixed sentence, what the run looked at (subject, scope, window, session threshold, time zone), every flag, with or without evidence, with the thresholds it used, and the evidence rows `--limit` allows. A threshold that differs from its default is marked `changed`. Nothing in the report depends on the clock or the version, so the same data and settings give the same text; the Markdown for a small dataset is a golden test (`tests/flags/__snapshots__/test_report.ambr`). The JSON names itself `heartline.flags/1` (docs/schemas.md once T091 writes it; decisions.md "Every JSON names its schema"). Its `evidence_span` key is `null` for a run over a whole subject and the pair of epoch seconds `[start, end]` when the evidence was narrowed to one session (the API's `session` parameter): it stays, with that one meaning, because the dashboard's session view reads it. The example is the same six made-up heartbeats, for one flag:

```text
$ heartline flags --flag future_time --markdown
# Flag report

Flags are evidence for a human reviewer, not verdicts.

- subject: `demo`
- scope: `all`
- window: all heartbeats
- session threshold: 900 s
- time zone: UTC

## Summary

| flag | evidence rows |
|---|---|
| `future_time` | 1 |

## `future_time`: 1 evidence row

Heartbeats whose time is later than the moment they were received: created_at when the row has one, else the moment the file that holds it was imported.

Could also be: A device clock set ahead, or a local time sent as if it were UTC, does the same, so look at whether the excess is a round number of hours (a zone) or arbitrary.

Thresholds used:

- `tolerance_s` = 300 (default)

| time | value | detail |
|---|---|---|
| 2023-11-14 09:00:30 | 630 | time is 630.0 s after created_at, when the server received it |
```

Thresholds are read from a TOML file, `--config FILE` or else `./heartline.toml` when that exists, and the defaults of the table above apply to everything the file does not name. A value in the file replaces the default for that run only; nothing is written back.

```toml
[sessions]
threshold_s = 900        # the gap that ends a session, for the session flags

[flags.future_time]      # one table per flag id, one number per parameter
tolerance_s = 600
```

For the session threshold the order is `--threshold`, then `[sessions]`, then 900 s. The file's shape is checked when it is read (an unknown section or key, a value that is not a number: `heartline.toml` is named in the error) and its meaning when the flags run (a flag or a parameter that does not exist, a value outside the parameter's range). With `tolerance_s = 700` the example above finds nothing, since the row is 630 s ahead, and the report says `changed, the default is 300` and still lists the flag.

## Adding a flag

Add a `Flag` to a module under `flags/rules/`, list it in that module's `FLAGS`, and register the module in `flags/rules/__init__.py`. Give it a golden that fires and a near miss beside it that does not (the tests of `clock.py` are the pattern: a value one tick either side of each boundary), change a boundary in the SQL and see a test fail before keeping the test, and regenerate the table above.
