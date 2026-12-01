# The cohort table

When you hold many subjects (the people in a program, or the profiles of a labelled sample), a
reviewer asks which of them to look at first and a model builder asks how they differ. The cohort
table answers with **one row per subject**: how much of it there is, what each engine credits for
it, how its sessions look (the median and the 90th percentile of every feature) and where each flag
found evidence. It is the per-subject builders side by side and nothing else: every value equals
what `heartline durations`, `heartline sessions`, the feature table and `heartline flags` give for
that subject alone, and a test holds each one to that.

The code is `heartline.cohort` (`build_cohort_table`, `render_json`, `write_parquet`,
`find_outliers`, `build_evidence_table`), and `heartline cohort` ([below](#the-command)) prints them.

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

The eight features of phase 3 are columns like the rest: the five of the `source` group
(`lag_min_s_p50`, `lag_median_s_p50`, `live_heartbeat_share_p50`, `live_prompt_share_p50`,
`editor_field_share_p50` and their `_p90`) and the three of the prompt group (`agent_sessions_p50`,
`prompts_per_credited_hour_p50`, `prompts_per_agent_session_p50` and their `_p90`). Whether the
detector reads a feature is a different question from whether the table has it: the table has every
feature, and features.md says which ones the default model leaves out and why. A source feature says
which tool sent the rows, so on this table it separates tools before it separates anything else.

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

## Where each flag found evidence

`heartline.cohort.evidence.build_evidence_table` is the flag half of the table by itself, with what
the table does not hold: the pieces of evidence. For every subject and every flag asked for (all
by default) it gives three numbers, and a subject with nothing has zeros, never a missing row:

<!-- evidence:start -->
| column | type | definition |
|---|---|---|
| `flag_<id>_rows` | BIGINT | The pieces of evidence of the flag. |
| `flag_<id>_sessions` | BIGINT | The sessions that have at least one piece of evidence of the flag. |
| `flag_<id>_credited_s` | DOUBLE | The seconds the hackatime engine credits inside those sessions. |
<!-- evidence:end -->

The last two are the cohort table's columns, made by the same function
(`subject.subject_flag_counts`), and a test holds them to it for all twelve subjects of the fixture.
The first is what `heartline flags` reports as a flag's evidence count, and a test holds it to
`build_flag_report`. Each flag comes with its description, **the sentence that says what else could
explain it**, and the parameters it was run with (`--config` replaces them, as for `heartline
flags`), and the table carries the sentence "Flags are evidence for a human reviewer, not
verdicts."

**The order.** By subject name unless a sort is asked for, and a sort is **exactly one flag id**
(the subjects with the most sessions of that flag's evidence first, then the most pieces of it) **or
exactly one column** (a column of numbers, largest first; `subject` and `label` in order, the
subjects with no label last). Ties are broken by subject name. Anything else is refused and the
message lists what can be given, and so does two names in one value. **There is no rank and no
column that combines two flags**: a subject with evidence of three flags is not worse than one
with evidence of two, because the flags ask different questions and each has its own innocent
explanations. A test checks every column's name and definition for a second flag.

## Outliers

`heartline.cohort.outliers.find_outliers` takes a column at a time. Over the subjects that have a
value it computes the median, the 10th and 90th percentile and the **median absolute deviation**
(MAD: the median of each value's distance from the median). A subject is an outlier in the column
when its **robust z**, its distance from the median over 1.4826 times the MAD, is beyond 3.5 (in
either direction; "beyond" means strictly: a z of exactly 3.5 is not). 1.4826 is the number that
makes the MAD an estimate of a standard deviation for bell-shaped data, and 3.5 is a convention,
not a finding; both are in the code as constants and the limit can be changed.

A cohort of nine with the column 1, 2, 3, 4, 5, 6, 7, 8, 100 has the median 5, the 10th percentile
1.8, the 90th 26.4 and the MAD 2 (the distances are 4, 3, 2, 1, 0, 1, 2, 3, 95, and the fifth of them in
order is 2). The scale is 1.4826 times 2, 2.9652, so the last subject has a z of 95 over 2.9652, 32.04,
and is the one outlier; the subject with 1 has a z of -1.35 and is not. The test file works this out
by hand, and a second column whose last value has a z of exactly 2 pins the comparison.

**Two cases say so and report no outlier.** Fewer than 8 subjects with a value: a median and a MAD
of a handful of numbers say nothing about what is usual (the spread is still given). And a MAD of 0:
more than half of the subjects have one value, so a distance from it cannot be scaled. Neither
divides by zero, and neither falls back to a standard deviation, because one outlier inflates a
standard deviation until it hides itself. A subject with no value in a column is not counted in it.

**Every output carries one sentence:** "An outlier is unusual compared with this cohort and says
nothing about why." A subject far from the others in `sessions` may have worked for a month and the
others for a week; one far in `night_share` may live in another time zone. The list says where to
look, and nothing about what is there.

## The command

`heartline cohort` has three subcommands. Each reads **every subject** in the database, so none takes
`--subject` (a `--subject` before the command name is ignored by them), and each narrows the
heartbeats with `--scope`, `--since` and `--until` and reads a date or a time with no offset in
`--tz`, as the other commands do. `--threshold` and `--config` are `heartline flags`' (the config's
`[sessions] threshold_s` and its `[flags.<id>]` tables), `--labels FILE` is a CSV `subject,label`
that adds to the labels in the files' headers, and `--json` prints one JSON document with every
subject.

**It takes time and prints nothing while it works.** A subject costs about 1.2 s however small it is
(the engines, the sessionizer and the features are each built once per subject), so a database of
200 subjects takes minutes before volume counts. T083 measured it, and there is no progress bar that
would make it look faster. **`--workers N` reads N subjects at once**, each on a cursor of its own,
and gives the same table or evidence: the rows keep the name order, and an error in a subject stops
the ones that have not started and is the one a single worker would have met (T083a). It pays for
many small subjects (200 of 5,000 heartbeats without features: 105 s on average one at a time and 43
s with `--workers 4` in the interleaved runs of architecture.md section 5) and hardly at all for a
few large ones (20 of 500,000: 43 s and 34 s, with twice the memory), where DuckDB already uses every
core for one subject. It is 1 by default, so nothing changes unless you ask.

The examples below are run by `tests/test_docs.py` on three subjects of one day each, made by
`heartline synth` (the profiles `autonomous`, `human` and `prompted`, seed 1) and stored by
`heartline import`.

### `cohort table`

The columns a reviewer reads first: the subject, its label, the heartbeats, the active days, the
sessions and what each engine credits. `--limit N` shows the first N subjects. Every column of the
table above, the feature percentiles and the flag columns included, is in `--json` and in `--out
FILE`, which writes JSON for a name that ends in `.json` and Parquet for `.parquet`. Any other name
is refused, and so is a file that exists unless `--overwrite` says to replace it, **before** any
subject is read. The file is raw, and the command says so after writing it, like a feature export
without `--redact`.

```text
$ heartline cohort table
3 subjects, a session ends after 900 s without a heartbeat, days in UTC
┌──────────────┬────────────────┬────────────┬─────────────┬──────────┬─────────────┬────────────┬──────────┐
│ subject      │ label          │ heartbeats │ active days │ sessions │ hackatime s │ wakatime s │ wakapi s │
├──────────────┼────────────────┼────────────┼─────────────┼──────────┼─────────────┼────────────┼──────────┤
│ autonomous-1 │ autonomous     │ 5540       │ 1           │ 5        │ 74725.0     │ 74245.0    │ 74245.0  │
│ human-1      │ human          │ 138        │ 1           │ 3        │ 13767.0     │ 17326.0    │ 16656.0  │
│ prompted-1   │ human-prompted │ 615        │ 1           │ 2        │ 13546.0     │ 19346.0    │ 19346.0  │
└──────────────┴────────────────┴────────────┴─────────────┴──────────┴─────────────┴────────────┴──────────┘
active days: days with a heartbeat. hackatime s, wakatime s and wakapi s: what the engine credits
for all of the subject's heartbeats, the gaps between sessions included.
120 columns in all: --json or --out FILE has them.
```

### `cohort outliers`

Each numeric column's outliers, most distant first, with the median beside the value. `--column
NAME` (repeatable) looks at those columns only and shows how each is spread (the median, the 10th
and 90th percentile and the MAD); `--z-limit` replaces 3.5. With fewer than 8 subjects nothing can
be reported, so the command says so and shows the spread of every column, which is all a handful of
subjects can tell. With 8 or more it says how many columns could not be tested (fewer than 8
subjects with a value, or a MAD of 0) and `--json` says which.

**A database with one subject is refused**: an outlier is unusual compared with the rest of a
cohort, and one subject has no rest. A database with none is refused too. A `--z-limit` that is not
a positive number and a `--column` that is not a numeric column of the table are refused before any
subject is read.

```text
$ heartline cohort outliers --column sessions --column heartbeats
3 subjects, outliers beyond a robust z of 3.5
An outlier is unusual compared with this cohort and says nothing about why.
Fewer than 8 subjects say nothing about what is usual, so no outlier is reported. How each column is
spread:
┌────────────┬──────────┬────────┬───────┬──────┬─────┐
│ column     │ subjects │ median │ p10   │ p90  │ mad │
├────────────┼──────────┼────────┼───────┼──────┼─────┤
│ sessions   │ 3        │ 3      │ 2.2   │ 4.6  │ 1   │
│ heartbeats │ 3        │ 615    │ 233.4 │ 4555 │ 477 │
└────────────┴──────────┴────────┴───────┴──────┴─────┘
```

### `cohort flags`

Where each flag found evidence, one line per subject and flag with evidence (the flag's `role`, the
pieces of evidence, the sessions that hold some and the seconds Hackatime credits inside them), then
what else could explain each flag that appears, in the two groups the report uses: "Signs that
nobody was attending" (role `evidence`), then "What produced these heartbeats" (role `context`, the
tool that sent the rows, which a person using the same tool shows too). Each note names the unit its
flag counts in (a heartbeat, a session, a Claude session or a day). `--flag ID` (repeatable) picks
flags. The groups only separate the notes: the rows of the table stay in the order of the flags, and
`--sort` orders the subjects by one named column as before. `--sort` takes exactly
one flag id or exactly one column: anything else is refused, before any subject is read, with the
choices listed. **There is no rank**: the first line says what the order is, and no number combines
two flags. `--limit N` shows the first N subjects that have evidence.

```text
$ heartline cohort flags
3 subjects, 14 flags checked, in order of subject
Flags are evidence for a human reviewer, not verdicts.
┌──────────────┬────────────┬──────────────────────┬──────────┬──────────┬──────────┬────────────┐
│ subject      │ label      │ flag                 │ role     │ evidence │ sessions │ credited s │
├──────────────┼────────────┼──────────────────────┼──────────┼──────────┼──────────┼────────────┤
│ autonomous-1 │ autonomous │ ai_coding_only_time  │ context  │ 5        │ 5        │ 74245.0    │
│              │            │ sparse_prompts       │ evidence │ 5        │ 5        │ 74245.0    │
│              │            │ round_the_clock_days │ evidence │ 1        │ 1        │ 17533.0    │
│              │            │ agent_tool_only      │ context  │ 5        │ 5        │ 74245.0    │
└──────────────┴────────────┴──────────────────────┴──────────┴──────────┴──────────┴────────────┘
2 subjects have no evidence of these flags.
evidence: the pieces of evidence. sessions: the sessions that hold some. credited s: what Hackatime
credits inside those sessions.
Signs that nobody was attending (role evidence):
sparse_prompts (Claude session): could also be: One large task given to an agent that then runs for
an hour, plan mode and a long refactor look the same, and a source that reports no prompt at all
looks like a session that had none, so a session needs at least one prompt to count.
round_the_clock_days (day): could also be: An all-nighter, a travel day across zones and a recording
left running look the same, and a day on which an editor's heartbeats fill the other hours is not
counted by this flag.
What produced these heartbeats (role context):
ai_coding_only_time (session): could also be: An agent run is ai coding whether or not a person was
prompting, watching or reviewing it, so this says only that no editor heartbeat carries the
session's time.
agent_tool_only (session): could also be: Every session of a person who prompts Claude Code by hand
looks the same, and so does a recording or an import, so this says which tool sent the rows and
nothing about whether anyone was attending.
```

The listing is for reading. The numbers of every subject and flag, with each flag's settings and
caveat, are in `--json`.

## A folder of reports

`heartline report --all --out DIR` writes the report of **every subject** in the database, each as
`heartline report --subject NAME` would write it, and an index to start from
([the guide](guide/cohort.md) runs it). In `DIR`, which is made when it does not exist (its parent
has to), there are:

- `report-<name>.html` and `report-<name>.md` for each subject, and
- `index.html` and `index.md`: the cohort table with a link on every subject's name, and under it
  each flag with what else could explain its evidence. `--format html` or `md` writes one kind of
  each.

**The file name is not the name.** A subject's name is data: it can hold a path separator, `..`, a
Windows device name such as `con`, a newline or nothing at all. The name of its file is `report-`
and the name's letters and digits (lower case, ASCII, anything else turned into one hyphen, 48
characters at most): `Alice Smith` is `report-alice-smith.html` and `../../etc/passwd` is
`report-etc-passwd.html`. Two names that come to one stem are told apart by the first 8 hex digits of
the SHA-256 of the whole name, from the second one in name order on, so the same subjects always get
the same names. A link is checked as it is made (`document.Link`): lower case letters, digits, `.`
and `-`, starting with a letter or a digit, never a value from the data. The real name is shown in
the table, as text.

**The index** has a row for each subject in name order unless `--sort` names another order, and a
sort is **exactly one flag id** (the subjects with the most sessions of its evidence first, then the
most credit inside them) **or exactly one column** of the cohort table (numbers largest first, a
subject with no value last; `label` in order, a subject with none last). Ties are broken by subject
name, anything else is refused before any subject is read with the choices listed, and there is no
rank and no column that combines two flags. The columns are the subject (a link), its label, its
heartbeats, its active days, its sessions, what each engine credits (written as the report writes
it, `1h 30m 00s`) and, for each flag, the number of sessions that hold at least one piece of its
evidence. They are the cohort table's, without the feature columns, so a subject costs the table's
fixed 1.2 s and not the features' time. The index and each report agree on what they share:
`tests/report/test_index.py` compares heartbeats, sessions, credits and which flags have evidence for
every subject of a database.

**The page is the report's page.** The index is a `Document` written by the same two renderers, with
the same escaping (`markup.esc` is the only way text gets in, and a name is only ever the text of a
table cell), the same `Content-Security-Policy` and nothing that runs or is fetched. The report's
escaping and no-network tests run on it with hostile subject names, and so does the browser test:
Chromium opens an index over script payloads in both colour schemes at 1,280 and 390 px.

**`--redact`.** One salt makes every pseudonym, so a subject has the same name in the index, in its
report and in a `privacy export` with that salt, and a project that two subjects share is one
pseudonym in both reports. The file names are made from the pseudonyms, never from the names. Each
report is built from the subject's redacted export read back (as `report --redact` does), and the
index from the same read-back data: the stored table with its names replaced would show the times
`--shift-weeks` moves and the labels people wrote. So a redacted index has no labels, and
`--subject-label` is refused with `--all`, since it would give every subject one name. The index
adds no string that the data can reach but the subject's pseudonym, which is in its report and
scanned there. The command prints how many strings and names its scans checked.

**What is checked before anything is written:** the sort, that `--out` is a folder (or can be made),
every file name against the files that exist (`--overwrite` replaces them) and, redacted, the salt.
Every report is built before the first file is written, so an error leaves nothing behind, not even
the folder. `--all` takes no `--subject` and no `--json`, since it writes files for every subject.

**It takes time and prints nothing while it works.** A subject costs what `heartline report` costs
for it plus its row of the table, which T083 measured (architecture.md section 5): without
features 0.4 to 0.8 s for a subject of 5,000 heartbeats and 2.4 s for one of 500,000, with every
feature 1.7 and 5.7 s. 200 subjects of 5,000 heartbeats took 157 s without features and 340 s with
them, 20 subjects of 500,000 took 47 and 115 s.

## In the dashboard

`heartline serve` shows the cohort as the **Cohort** view of the dashboard (`web/src/cohort/`, T082), over three endpoints ([web.md](web.md)): `/api/cohort`, `/api/cohort/outliers` and `/api/cohort/flags`.

- **The table** has every column of `cohort table` except the features' medians and 90th percentiles, which are most of what a subject costs and which a dashboard has no use for (`cohort table --json` has them). Each column head is a button: it puts the rows in the order of that column, numbers largest first and a subject with no value last, text A to Z, and a second click on the same column goes back to the name order. The head of the column the rows are in the order of has `aria-sort` and an arrow, and no other head has either. **The order is the library's** (`cohort.order.ordered`, asked for with `sort`), not a second copy of it in the browser, and a browser test compares the page's order with the API's. The subject's name is a button that opens that subject's overview.
- **Who stands out** is `cohort outliers` over the same table: one sentence for each subject beyond the limit in a column (what its value is and how far from the median in robust z, nothing about why), and, for the columns with no test, the API's reason once and the columns it applies to. With fewer than 8 subjects every column has none, and the page says so. A database of one subject is not asked: a sentence says an outlier needs a rest of the cohort to be unusual against.
- **Where each flag found evidence** waits for a button, because it reads every subject again. It shows each flag, what it looks for, what else could explain it and the subjects with evidence, each with its pieces of evidence, its sessions and the Hackatime credit inside them, never a number that combines two flags.
- **It reads nothing until the viewer first opens it**, and then stays mounted like the other views: switching away and back asks for nothing again. The table costs about half a second a subject, so a dashboard that read it on load would charge every viewer of the overview for a page they may never open.

## Decisions

- **The dashboard's table has no feature columns, and the server keeps the tables it builds (T082).** Every subject costs about half a second with no feature (3 subjects: 1.4 to 1.7 s for the table, 1.6 s for the evidence table, 3 s with every feature, one run of run 030 with the loop at 6.2 s), and the page asks for one table three times: to show it, to sort it and to look for outliers. `web/tables.py` keeps the last four by window, zone, scope and threshold. That is safe because the app opens the database read-only for its whole life, so nothing it was built from can change, and one lock covers a build so the requests of one page load share it. At scale (T083) the first table of 200 subjects of 5,000 heartbeats takes 157 s, so the page says "Loading…" for that long once. Rejected: sorting in the browser (a second copy of the order that could drift, though cheaper), no cache (a click on a sort button would read every subject again) and a cache that never forgets (a viewer who moves a window by a second at a time would fill memory).
- **Subjects are read at once only when asked, and the API asks for `min(4, cores)` (T083a).** The
  library's `workers` and the commands' `--workers` are 1 unless given, so a table is built the way
  it always was and nothing runs in a thread without a request. The dashboard waits for the first
  table and does not choose, so the API takes four, the count at which the trial stopped gaining:
  that is 2.5 times on a wide cohort and 1.25 times on a deep one, whose peak memory doubles (see
  above). Rejected: a number chosen from the subjects' sizes (nothing measured says where 5,000
  heartbeats turn into 500,000), processes in place of threads (a read-only database is opened once
  and a cursor is the way DuckDB shares it) and a thread for each subject (200 statements' worth of
  temporary tables at once).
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
- **`--limit` counts subjects and `--out` belongs to `table`.** The listing of `table` and `flags`
  can be cut to the first N subjects (the ones with evidence, for `flags`), and says how many are
  left; `--json` and `--out` always hold all of them. Only the table has a file writer, so
  `outliers` and `flags` are saved with `--json` and a redirect.
- **`cohort flags` prints one line per subject and flag with evidence, not a column per flag.** Ten
  flag ids make ten column headers that a terminal folds in the middle of a word, and a row of ten
  counts invites the reader to add them up. A subject is shown once, with the flags it has evidence
  of under it, and the subjects with none are counted in one line.
- **The commands refuse before they compute.** The checks that need no subject (the output name, a
  limit, a column, a sort, a flag id, a zone, a threshold, a config, a labels file) run first,
  because the table takes about a second a subject and a typo should not cost minutes. The one
  refusal that needs the database, a cohort of fewer than two subjects for `outliers`, reads only
  the list of subjects.
- **Every registered feature is a column pair.** The table has about 95 columns by default and a
  caller can pass fewer features. Dropping a feature is a decision a reader of the table cannot
  see, so none is dropped by default. The detector's smaller default set (T085) is its own.
- **A report's file name is `report-` and the name's letters, with a hash only on a collision
  (T081).** Rejected: the name with its odd characters escaped (a `..` or a `con` is still a
  path or a device on Windows), a number in name order (adding a subject would rename the files
  that follow it and break links people kept), a folder for each subject (`con` is a device as a
  folder too) and a hash on every name (`report-demo-3f9a1c2e.html` for the common case). The
  hash is of the whole name, so a name always collides the same way.
- **The redacted index is read back like each report, and has no labels (T081).** Rejected: the
  stored table with its subject column replaced, which shows `first_time` and `last_time` as
  stored whatever `--shift-weeks` did, and the labels a person wrote; a leak scan of that table
  would have to know every column that can carry a stored fact. Built from the export it is what
  someone given the exports makes, by construction, and it shares the report's scan.
- **`--all` makes its folder, `report --out` does not (T081).** One report goes to a file or
  into a folder that is there, because a name that is neither is most likely a typo. With `--all`
  the folder is the product, a name that is neither is a new folder, and a parent that does not
  exist is the typo. A file where the folder should be is refused.
- **The index has no feature columns and, per flag, one number (T081).** The sessions with
  evidence are what a reviewer sorts by, and the credit inside them is in `cohort table --out`.
  A column per flag and per number would be 30 more columns beside a name on a phone.

## What it is not

- It is raw. The `subject` column holds the names the database holds, so a cohort file must not be
  shared as it is, like a feature export without `--redact`.
- A median over sessions says nothing about the time of day, the person's setup or why a value is
  what it is. A table of ten subjects is ten numbers per column and no more.
