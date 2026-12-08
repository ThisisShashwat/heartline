# Changelog

What changed in each version of heartline, in the style of [Keep a Changelog](https://keepachangelog.com/).
The version is the one in `pyproject.toml`. `docs/releasing.md` is the release
checklist and says what is still undecided.

## [Unreleased]

### Changed

- **The demo has no notice above its pages.** The home page, every view of the dashboard and the
  sample report no longer open with "Demo data, synthetic". The home page still says its subjects
  are invented, the report still says its data is generated (as `heartline report` does for any
  input from `heartline synth`), and the link back to the home page stays (`docs/demo.md`).
- **A table never cuts a value to fit the window.** At 80 columns, the default of macOS Terminal and
  most Linux terminals and what is used when output goes to a file, `sessions`, `durations compare`,
  `gaps`, `inspect head` and `cohort table` printed `2024…` for a time and `(0.8…` for a ratio. A table
  that would not fit is now printed as a block for each row, each line a column's name and the whole
  value; a table that fits is drawn as before (`docs/cli.md`, "Tables and the width of the window").
- **The sentences under a table wrap to the window**, at most 100 columns and without a space left at
  the end of a line. `gaps` and `sessions` broke theirs in the middle of a sentence at 80 columns.
- **An error or a warning of `import`, `verify` and `runs` is one line**, as `docs/cli.md` says of
  errors. `import` wrapped them at the window and left a space at the end of the first line.
- **`heartline --help` lists the commands in boxes**, the way in first: *Start here* (`synth`,
  `import`), *Read the hours*, *Report, serve and compare*, *Data, privacy and schemas* and *AI agents
  and detection*. It was one box of 23 commands with `days` first and `import` the eighth.
- **A time is never split at its space.** At 80 columns the time range in the table `import` prints
  was five lines in a cell (`2024-01-01`, `08:36:33Z`, `to`, ...); a table that cannot hold a time
  whole is now printed as blocks, with the range on one line.
- **`heartline serve` without a built dashboard names both steps**: `npm --prefix web ci`, then
  `npm --prefix web run build` (the second alone fails on a fresh checkout).
- **A window or a scope that selects nothing is a warning.** `sessions`, `gaps`, `breakdown`,
  `durations`, `durations compare`, `flags`, `report` and `features export` printed zeros or an empty
  table for `--since 2023-11-15` on data that ended on the 14th, and `flags` said `none with evidence`.
  They now print `warning: subject demo has 11 heartbeats (...) and none is in the window since ...` on
  stderr first, and the output as before.
- **`cohort table`, `cohort outliers`, `cohort flags` and `report --all` say when a window or a scope
  leaves a subject nothing.** They printed a row of zeros for each subject (and `cohort flags` said
  `2 subjects have no evidence`) for `--since 2025-01-01` on data of 2024. They now print one stderr
  line first: `warning: the 2 subjects have 39725 heartbeats (...) and none is in the window since ...`
  when no subject has a heartbeat in it, and `warning: 1 of 2 subjects has no heartbeat in the window
  since ...: human.` (five names at most) when only some have none. The output is as before.
- **`--timeout 0` says `the timeout must be a positive number of seconds, got 0.0`.** It named the
  internal field, `error: timeout_s must be a positive number`, where `--threshold` already said
  `the session threshold must be ...`.
- **`heartline import` names the subject its rows went to.** The table had a `subject` nowhere:
  with `--subject` left out the rows went under `default` and nothing said so. It is a column of the
  table now, and `subject` is a key of each file in `--json` (a new key: `heartline.import/1` keeps its
  major version).
- **The report says `The rows add up to 1h 36m 28s more than the 18h 37m 48s ungrouped` where it said
  `The split lost -1h 36m 28s of 18h 37m 48s`.** Under the group attribution gaps are measured inside
  each group, so the rows can add up to more than the total; a negative loss read as a typing
  mistake. A split that loses time still says `The split lost 30s of 3m 30s`. (`lost_s` in the JSON is
  unchanged, negative when the rows add up to more.)
- **The suite runs on Python 3.14 in CI as well as 3.12, and the package says so.** A `newest-python`
  job runs the whole suite (the same lock file, Linux) because `uv tool install` and `uvx` take the
  newest Python that `requires-python >=3.12` allows, which is what a stranger runs; the classifiers
  now name 3.12 and 3.14 (3.13 has no job, so it is not claimed), and `tests/test_ci.py` fails when a
  classifier has no job or a job's Python is not claimed.
- **A `--since`, `--until` or `--as-of` that is not a time shows the forms it reads.** `05/01/2024`
  gave `is not epoch seconds, a date or an ISO 8601 time`, which does not say which date;
  it is now `is not a date (2024-01-05), an ISO 8601 time (2024-01-05T09:30) or epoch seconds`.
- **`heartline db info` lists the subjects.** After several imports there was nowhere to ask which
  subjects a database holds (`subjects: 2: auto, human`, ten names at most and then `and N more`);
  `--json` has all of them under `subjects`, a new key (`heartline.database-info/1` keeps its major).
- **A database that cannot be opened says why and what to do.** A path in a folder that does not
  exist is `its folder does not exist, create it first` (it printed the path twice and DuckDB's
  `IO Error`), and a file that another process holds (`import` while `serve` runs on it) adds that
  another process has it open and that stopping it is the way out.
- **`heartline import` says where the rejected rows are when only some are rejected**: a warning
  line, `5 of 10 rows were rejected`, with the command that lists them (`heartline inspect rejects
  --import-id N`). The pointer was printed only when every row of a file was refused.
- **`heartline sessions` with no session to list says `no sessions`**, where it drew a table of
  headers cut to fit the window (`hear…`, `pro…`) over no row.
- **`heartline import` is clearer about two things.** A second import of the same file shows `-` for
  the time range of the rows it inserted (it was an empty cell), and a file in no known format says
  `error: notes.txt: cannot tell the format, pass --format with one of: ...` (it named the file twice
  and did not say which option to pass).
- **`heartline serve` says when its port is taken**: `error: port 8000 is in use on 127.0.0.1, pass
  --port with another number`, exit status 1. It printed `serving ...` and then uvicorn's
  `[Errno 10048] error while attempting to bind`, exit status 3.
- **`heartline flags` says how many flags have evidence** in its heading (`14 flags checked, none with
  evidence`), and `1 flag checked` where it read `1 flags checked`.
- **No line of a command's output ends in a space**, at any width: a heading that wrapped kept the
  space where it broke, and a table's title was padded to the table's width.
- **`heartline breakdown` without `--by` splits by project**; it was a usage error (exit status 2).
  `--by` still takes `language`, `category`, `editor`, `operating_system` and `machine`.
- **`heartline verify FILE --db X` says what `verify` reads.** It was Click's `No such option: --db`;
  it is now a usage error, `verify reads the FILE it is given and opens no database` (exit status 2).
- **The leak scan line of `report --all --redact` is the same on every machine.** It counted this
  computer's user name and host name among "names", and a Mac's host name has two forms, so the same
  data printed a different number there. It now counts the stored names and says that this computer's
  own are looked for as well: `22 strings against 217 stored names, this computer's user and host names
  and 9 patterns`. `heartline privacy scan` says the same on a clean file (`--json`'s `literals` still
  counts every name looked for).
- **`heartline days --help` and `heartline import --help` print their options at 80 columns without
  cutting a name.** `--exclude-browser-time` and `--allow-overlap` had a `--no-...` twin that
  changed nothing (both are off unless given), and the second name made the options box so wide that
  `days --help` printed `--exclude-browse…`. Both are plain flags now; a test fails a flag with a
  twin and a help screen with a cut name.

- **`heartline import` of a file with no heartbeats says so.** It printed `Imported` and a row of
  zeros; it now adds `warning: empty.json: the file holds no heartbeats` (exit status 0, and the
  warning is in `--json`'s `warnings`). The same line shows up when `--format` names a format that
  the file is not in, which also reads no row.

- **`heartline gaps` on a subject with no gap prints no empty table.** One heartbeat made a
  `longest gaps` heading over a header and no rows; the heading and the table are left out then.

### Fixed

- **`heartline cohort table --json` with only `--since` or only `--until` no longer fails.** It
  stopped with `error: 1 validation error for _CohortTableOutput` and printed nothing: the open end
  of the window is `null` in the document (as the code always wrote it) and the schema said a
  number. `heartline.cohort-table/1` now allows `null` in that place (`docs/schemas.md` says why
  this needs no new major version). A test now runs every command that takes a window and prints
  JSON with each end alone.
- **`heartline report --all` with only `--since` or only `--until` no longer crashes.** The index
  wrote the open end of the window as a time and stopped with `OverflowError: timestamp out of range`.
  It says `window 2024-01-01 00:00:00 to open` (or `open to ...`).
- **A name with control characters cannot drive the terminal of the person who reads it.** A project,
  file or language called `\x1b[2J` cleared the screen of whoever ran `breakdown`, `sessions`, `gaps`,
  `inspect head` or `flags` on the data, and the Markdown and HTML reports held the raw character. Each
  control character of a name is now shown as its escape (`\x1b`, `\t`; a tab also made Rich drop the
  text after it). `--json` was never affected (`docs/cli.md`, "Names with control characters").
- **A project, file or subject name that the output's encoding cannot hold is not a crash.** On
  Windows, a command whose output went to a pipe or a file (`heartline breakdown > out.txt`) wrote in
  the ANSI code page, and a project called `🚀 launch` stopped it halfway through a table with `error:
  'charmap' codec can't encode character`. The character is now printed as `\U0001f680` and the rest
  as it is, and a table is laid out at the width of the escape, so its columns stay in line
  (`docs/cli.md`, "Characters the output cannot hold").

## [1.0.0] - 2026-12-01

The first release. heartline imports Hackatime, WakaTime and wakatime-cli data, reproduces how
Hackatime, WakaTime and Wakapi credit time, rebuilds sessions and explains the difference between
engines heartbeat by heartbeat, raises explainable flags (patterns with their innocent explanations,
never verdicts), reports on one subject or compares many, and shows it all in a command line, a local
dashboard and a static demo over synthetic data.

### Release notes

- **What is stable.** The command line (every command takes the same four options, and says in one
  `error:` line and an exit status what went wrong), the JSON documents (each starts with a `schema`
  string, and `docs/schemas.md` says what a change may do to one: a new optional key
  keeps the major version, a removed, renamed or retyped key bumps it) and the five input formats.
- **What is judgement.** The flags' default thresholds are a reviewer's judgement, not measured on real
  data, and each flag says what else could explain the same pattern. The duration engines are labelled
  with how sure we are of each: `hackatime` is Hackatime's own SQL and gives the same totals on every
  input tested, `wakatime` follows the documentation and has not been checked against the server, and
  `wakapi` is a port of its Go code.
- **What is experimental.** The agent-session classifier (`heartline detect`) is a baseline trained on
  synthetic data and must not be used for a decision about a person
  (`docs/model-card.md`).
- **What was tested on.** Every fixture and the demo are synthetic. One real Hackatime export was
  checked, with aggregates only, and found and fixed four defects; no WakaTime dump or API listing has
  been run. `docs/architecture.md` section 11 lists what real data would settle.
- **The demo.** `uv run heartline demo build --public` builds a static site (a dashboard, a sample
  report and the user guide) that opens from disk with no server; `.github/workflows/pages.yml` publishes
  it to GitHub Pages. Its build fails on a broken link.
- **No license is granted yet.** The package has none; see `docs/releasing.md`.
- **How it was built.** With Claude Code; the commits carry its `Co-Authored-By` trailer.

### Catching unattended agent time

- Eight features: `lag_min_s`, `lag_median_s`, `live_heartbeat_share`, `live_prompt_share` and
  `editor_field_share` (how a session's heartbeats arrived and whether an editor filled in a field),
  and `agent_sessions`, `prompts_per_credited_hour` and `prompts_per_agent_session` (Claude sessions
  and prompts). The five source features say which tool sent the rows, and a person prompting the same
  tool looks the same. Left out of the detector's default set until the retrain (T115, below).
- Four flags: `sparse_prompts` (one Claude session, at least half an hour of credit and at most two
  prompts for each credited hour), `unbroken_agent_session` (a session of six hours or more in which no
  editor filled in a field), `round_the_clock_days` (a local day in which heartbeats no editor filled in
  fall in 22 of the 24 clock hours) and `agent_tool_only` (every heartbeat a minute or more late and no
  editor field). `continuous_coverage` stays at 24 hours: an editor session can run for most of a day
  with no pause, so a lower limit would flag ordinary editing.
- `Flag.role` is `evidence` or `context`; `ai_coding_only_time` and `agent_tool_only` are context. `role`
  is an optional key of the flags JSON, the API and the report model (no schema changes its major
  version). Flags can ask for `local_time` (`Flag.local_time`).
- A time shift (`subject_relation(shift_s)`) moves `created_at` with `time`, and the leakage guard
  allows `created_at` only as a lag and `ai_session` only counted.
- Comparison sets on real data: `store.subject_copy.copy_rows` copies the rows that satisfy any
  condition into a subject (`copy_project` is its project case), so a set of one tool's rows can be
  compared with the rest. No flag's default or role changed.
- `heartline synth`: an agent's heartbeats (the `autonomous` profile and the agent's rows of the
  `prompted` one) are stored at least a minute after their time, median about two minutes, as the
  Claude Code plugin's sync does; an editor's rows stay one second late. Nothing else a profile writes
  moved (`synth/source.py`, docs/synthetic.md "When each heartbeat is stored").
- The classifier's choice among the newer features (T115): the default set now reads
  `prompts_per_credited_hour` and `prompts_per_agent_session` (25 features) and leaves out the five
  source features and `agent_sessions`, each with its reason in `detect.models.EXCLUDED` or `READ`
  (and docs/features.md). Reading the source features made a model fitted on the invented cohort
  worse at telling agent-driven sessions from ordinary Claude Code work. A seventh check,
  `source_features`, reports what they would add to any table. The model card has a table of the
  score with and without each group; its numbers did not move (the cohort is separated perfectly by
  any set), and "What a score on real data means"; the runbook has the same advice for a user's own
  table.
- The report's flags in two groups (T117): "Signs that nobody was attending" (the `evidence` flags) and
  "What produced these heartbeats" (the `context` flags). Every flag has a `unit` (a heartbeat, a
  session, a Claude session or a day) and a `look_next` sentence that names a column or a view and
  never says what to decide (`DECISION_WORDS`); both are optional keys of the flags JSON, the API and
  the report model, so no schema changes its major version. The report prints them under each flag,
  counts "Evidence: 3 sessions" in the unit, and its summary says when no flag has evidence and when
  only the flags about the tool do. A redacted report of the synthetic autonomous profile, which fires
  each flag of milestone 15, passes the leak scan.
- `heartline demo build --public` (T118a) builds the copy of the demo for a public site: its
  documentation is the user guide and four reference pages (`cli`, `formats`, `schemas`, `model-card`),
  built from a list of pages with links to other pages made into words and stretches fenced as internal
  cut out, and the build fails, naming the file and the kind of marker, if any file of the folder holds
  personal or internal text (`heartline.demo.markers`, docs/demo.md "The public build"). The
  dashboard's runs view no longer names a particular run log. The Pages workflow builds the public
  copy.
- The cohort page and the dashboard group flags like the report (T118). `heartline cohort flags`
  prints each flag's `role` and gives the innocent explanations in the two groups, each flag with the
  unit it counts in; the index of a folder of reports (`report --all`) groups its flags the same way;
  the dashboard's session detail and its cohort view show the two groups, each with its sentence, and
  each flag's unit and what to look at next (the titles are `web/src/flagGroups.ts`, held to the
  report's by a test). `role`, `unit` and `look_next` are optional keys of `heartline.cohort-flags/1`
  too, so no schema changes its major version. A table sorted by one named column is sorted as before.
- The demo shows the new evidence (T119): on the synthetic `autonomous` subjects `sparse_prompts`,
  `unbroken_agent_session`, `round_the_clock_days`, `agent_tool_only` and `ai_coding_only_time` have
  evidence, and on no `human`, `prompted` or invented-prediction subject; `continuous_coverage` stays
  quiet on all of them at 24 hours (`tests/demo/test_flags.py`). The sample report shows both groups.
- The dashboard's daily bars are one stop of the keyboard (T093a): the arrows, Home and End move
  between days (a roving tabindex) and one Tab leaves the chart, where it used to take about thirty.

### Report

- `heartline.report.build_report` assembles the data of a reviewer's report as one typed object
  (`heartline.report/1`): source, window, hours per engine with every pair explained, days and the
  streak, projects under both attributions, sessions, gaps, flags with evidence, the credited time by
  local day and hour, and the fixed list of what a report cannot tell you. Each part equals the
  `--json` of the command that shows the same thing.
- `heartline report --out PATH` writes the report as one HTML page and as Markdown, side by side
  (`--format html|md|both`, `both` by default; `PATH` is an existing folder, which gets `report.html`
  and `report.md`, or a file whose name the other shares; `--overwrite` to replace; every file is
  checked before any is written): a summary of at most 120 words, then each part opened by a plain
  sentence, ending with what the report cannot tell you. The HTML is one file with no script and
  nothing fetched, in light, dark and print styles, with a bar of what each engine credits and loses,
  a histogram of gaps and a day by hour grid, each with a text description and its data as a table.
  The Markdown and the HTML are made from one document, so they say the same. `--project NAME` puts a
  project first, `--as-of` sets the day the streak is counted at (the last heartbeat by default), and
  `--json` prints the data. It is raw: it names projects and files and says not to forward it.
- `heartline report --redact` (with `--salt-file`, `--subject-label`, `--keep-branch`,
  `--shift-weeks` and `--whole-seconds`, which mean what they mean for `privacy export`) builds the
  report from the subject's redacted export read back, scans every string of it that the data can
  reach for the names stored for the original subject, and writes nothing when it finds one. Both
  files open with a notice that names the salt's id and the options, never the salt or the number of
  weeks. Someone who is given only the export and imports it makes the same report, and every number
  is the raw report's. `docs/privacy.md` has a "Reports" section held by a test.
- A guide page for the report (`docs/guide/report.md`: what each part says, how to read the
  differences between engines, `--project`, `--redact`) and `docs/reviewing.md`, for the person who
  reviews hours and the person who holds a real export for the first time: the reviewer's questions and
  where the report answers each, the order to run `import`, `inspect rejects`, `report` and `verify`,
  what to write down for every surprise and how to add a synthetic fixture for it, and the steps that
  measure the transcript predictor. Every command on both is run by a test, and the first screen the
  guide quotes is checked against the report. A test holds the proxies of "understand it in two
  minutes" (summary at most 120 words, headline at most 400, the headline numbers before the first
  heading of detail); whether a reviewer does is an open row in `architecture.md` section 11.

### Runs

- A run with no end event (a session killed before its end line was written) is shown as
  `incomplete` and is never dropped. `heartline runs load --transcripts DIR` takes its end from the last
  line of the transcript that started with it, stores where each end came from (`runs.end_source`, a new
  migration), and `runs`, `runs validate` and `/api/runs` say so. Without a transcript the window runs to
  the next run's start, and the output says that too. The status word `no end` is now `incomplete`.
- A run keeps its first start event and its first end event. A later one is ignored, and `runs load`
  and `runs validate` warn about it, naming the run (the count is stored in `runs.repeats`, a new
  migration). A real log had one: a second end line (exit 127, no session) for a run that already had
  its real end.
- An empty `session_id` in an end line (a run killed by SIGTERM) is no session id.
- `heartline transcripts predict --os windows` stores a `file` entity with forward slashes, as a real
  Hackatime export does, and `--sync-times-from SUBJECT` takes the syncs of the rewrite from the
  `created_at` of an observed subject. Together they made the prediction match a real export:
  Hackatime credit within 0.16 percent over 30 runs and precision and recall of 0.91 at 10 s.

### Import

- **A source row id is part of the dedupe key** (a new migration re-keys the stored rows that have
  one). A real Hackatime export writes `time` in whole seconds, so two server rows of one second that
  differ only by `id` were merged (764 rows of a first real export of over a hundred thousand). A fresh
  import now reads and inserts all of them. A row with an id never equals one with none, so the same heartbeat
  seen through an export and a wakatime-cli queue is stored twice.
- A real export of one account was imported with no reject and no unknown key, and its own
  `total_duration_seconds` is within 10 s of the engine's total (docs/formats.md).

- `heartline import` reads heartline's own export: the `.json` or `.parquet` file of `heartline privacy
  export`, raw or redacted, as the format `heartline-export`. A Parquet file is found by its first bytes
  and a JSON array by a `source_format` key in its first row. The rows keep the format they were read
  from, and the credit, sessions and features of a redacted export equal those of the data it was made
  from. The overlap check now compares the kind of import and not the format of the rows.

### Hardening

- Every place the code reads a file somebody else wrote is listed in `docs/robustness.md` with the test
  that holds it, and a test fails for a reader that has no row. A file that is a corrupt gzip or zip, an
  encrypted zip, a zip with a method or a name Python cannot read, or a text file that is not UTF-8 is
  an `error:` line and exit status 1 at `import`, `verify` and `--user-agents`, where several of them
  were a traceback. The error is the first line of the parser's message, and a zip that needs a password
  says so.
- A value nested a thousand levels deep in a row, an `export_info`, `runs.jsonl`, the report beside an
  export, the user agents file or `heartline.toml` no longer raises `RecursionError`: a reject or a meta
  that cannot be stored is kept as a note, and the two config readers raise an error that names the file.
- A `heartline.toml` that is not UTF-8 names the file in its error.
- Known limits: ijson refuses an integer beyond 2^63 - 1 (the file is refused whole), and a file nested
  100,000 levels deep is not refused quickly (`docs/robustness.md`).

- A time zone name that a Windows file name cannot hold (`"`, `|`, `?`, `*`, `<`, `:`) is an unknown
  zone, a 400 from the API and an `error:` line from the command line; it was a 500 and a traceback
  there (`ZoneInfo` raises `OSError` for it on Windows).

### Cohort

- `heartline cohort table` is one row per subject: the heartbeats, the days with one, the sessions,
  what each engine credits, the median and 90th percentile of every feature over the subject's
  sessions and, for each flag, the sessions with evidence and the seconds inside them
  (`heartline.cohort.build_cohort_table`, 96 columns; `docs/cohort.md`). The listing shows a handful
  of columns, and `--json` and `--out FILE` (JSON for `.json`, Parquet for `.parquet`) hold all of
  them. The file is raw, with the subject names as stored.
- `heartline cohort outliers` lists the subjects whose robust z (distance from the median over 1.4826
  times the median absolute deviation) is beyond 3.5 in a column, and says that fewer than 8 subjects
  report no outlier and a MAD of 0 cannot be scaled. A cohort of one subject is refused.
- `heartline cohort flags` shows where each flag found evidence, subject by subject, with what else
  could explain each flag. `--sort` takes one flag id or one column; there is no rank and no number
  that combines two flags.
- Each takes a second or two a subject and subjects are read one after another, so 200 subjects of
  5,000 heartbeats take 157 s without features and 340 s with them, and 20 subjects of 500,000
  take 47 and 115 s (measured in T083, architecture.md section 5).
- `--workers N` reads N subjects at once, each on a cursor of its own, for the same table
  (`heartline.cohort.parallel`; 1 by default). Measured on 200 subjects of 5,000 heartbeats without
  features: 105 s on average one at a time and 43 s with 4 workers, and 1.25 times on 20 subjects of
  500,000, where the peak memory doubles. The API reads `min(4, cores)` subjects at once.
- `heartline report --all --out DIR [--sort KEY]` writes the report of every subject
  (`report-<name>.html` and `.md`) and an index (`index.html` and `index.md`): the cohort table in the
  order of one flag id or one column (by name when left out), a link on each subject's name, and each
  flag with what else could explain it. The file names are made from the name's letters and digits,
  never the name; the index is the report's page, with no script, the same escaping and policy. With
  `--redact` one salt makes every pseudonym, the file names and the index are made from them, and one
  scan hit stops the folder (docs/cohort.md "A folder of reports", docs/guide/cohort.md).
- `GET /api/cohort`, `/api/cohort/outliers` and `/api/cohort/flags` serve the cohort over HTTP
  (docs/web.md): the table without its feature columns, in name order or the order of one column or
  flag, the spread and outliers of each numeric column, and where each flag found evidence with what
  else could explain it. The app keeps the last four tables it built, so sorting and looking for
  outliers do not read every subject again.
- The dashboard has a **Cohort** view (docs/cohort.md "In the dashboard"): the table with a sort
  button in every column head and `aria-sort` on the one head the rows are in the order of, who stands
  out, the flags' evidence when asked for, and a link from a row to that subject's overview. It reads
  nothing until it is first opened.

### Detector baseline

**The model is a placeholder: it is fitted on invented data and measures nothing about real
behaviour (docs/model-card.md says what it is and must not be used for).**

- `pip install 'heartline[detect]'` adds scikit-learn (the extra `detect`; `uv sync` has it in the
  dev group). Nothing else in heartline imports it: `import heartline.detect` without it stops with
  the way to install it, and the command line, the API and the wheel without the extra do not touch
  it.
- `heartline.detect.dataset` loads a labelled table of sessions from the Parquet of `heartline
  features export --runs` or from a database (a label per subject, from a CSV or the header of its
  file), and refuses a table with no label, sessions without one or only one label.
  `heartline.detect.split` makes folds that never put a run or a subject on both sides of a fold,
  with every label in every training and test set, and the same folds whatever order the groups
  come in.
- `heartline.scoring.model` is a fitted model as a JSON file and its score in pure Python: a
  logistic regression (L2, balanced) or a depth-3 tree, a missing feature replaced by the median of
  the training rows with a column that says it was missing (never a 0), the features' versions and
  fingerprint checked against the table. The file is read as JSON and never run, so a model can be
  shared and read by eye. `heartline.detect.models` fits both with scikit-learn and the two scores
  agree to 1e-9 (Hypothesis). The default features leave out the time of day and what a worker's own
  setup fixes (docs/features.md "Which features a model reads").
- `heartline.detect.evaluate.evaluate` scores a model on groups it was not fitted on: per fold and
  pooled ROC AUC, average precision, balanced accuracy at a threshold taken from the training
  sessions, the Brier score, a reliability table, a logistic model's coefficients and permutation
  importance, all from the pure Python score that a shipped file is run with
  (`heartline.evaluation/1`, with a Markdown rendering).
- Six checks come with every evaluation (`heartline.detect.checks`): a label shuffle, group
  overlap, the score with and without the features a launch fixes and the hours of the day, identity
  columns and a four week time shift. A group on both sides of a fold and an identity column as a
  feature stop the evaluation with a `LeakageError`; the rest report `pass`, `fail` or `skipped`.
- `heartline detect evaluate`, `fit`, `score` and `explain`: evaluate a table (a runs export or
  every subject of a database), write a model as a JSON file, give each session of a subject the
  probability a model file assigns with what moved it (`heartline.scores/1`), and read a model file
  in words. `evaluate` and `fit` need the extra; `score` and `explain` run without scikit-learn.
- docs/model-card.md (what the baseline is, what it must not be used for, its numbers on the
  synthetic cohort held to a test, what the checks cannot see and the known failure modes) and
  docs/detector-runbook.md (how to run `evaluate` on real labelled data when there is some).

### Schemas

- Every `--json` output and every API answer starts with a `schema` key,
  `heartline.<name>/<major>`, and has a model that describes it (`heartline.schemas.registry`,
  `heartline.commands.outputs`, `heartline.web.models`). `import`, `inspect head`, `inspect
  rejects`, `runs` and `runs validate` printed top-level lists, which cannot carry a key, so they
  are objects now (`files`, `rows`, `runs`), and so is `GET /api/subjects` (`subjects`; the dashboard
  reads it that way). A mapping that drifts from its model fails where it is printed.
- `heartline schema [NAME] [--list]` prints the JSON Schema of one document or lists them all; the
  files are generated by `scripts/dump_schemas.py`, committed and packed in the wheel
  (docs/schemas.md). The compatibility rule: a new optional key keeps the major version, a removed,
  renamed or retyped key bumps it, and a bump needs a line here; four tests
  hold it. The fourth compares the files with a copy frozen at the last release
  (`scripts/dump_schemas.py tests/schema_baseline`, a step of docs/releasing.md), which does not move
  with every commit as the last commit's file does; it is skipped until a release has been frozen.

### Static demo

- `heartline demo build [--out build/demo]` builds a static site that needs no server and holds only
  synthetic data: the dashboard (`npm run build:demo`, one classic script that opens from `file://`
  and reads `demo-data.js`, a snapshot of every answer the dashboard can ask of the API, in place of
  `/api`, with a banner on every view), a sample reviewer report with a link back, the documentation
  and a home page that links them. `heartline demo snapshot --out DIR` writes the snapshot alone
  (docs/demo.md). It refuses a folder that is not new, empty or an earlier build.
- `.github/workflows/pages.yml` builds it and deploys it to GitHub Pages on a push to `main`; it has
  never run, and nothing is published.
- Browser tests open the built folder from disk with no server behind it (the Playwright project
  `static`).

### Privacy

- The leak scan no longer refuses a real account's harmless names. Found on a real export: a file
  or library name made only of parts of the words the
  export keeps (a file called `claude` beside the editor `claude-code`, a library called `time` beside
  `wakatime`, a folder called `drive` beside the redaction's own `~drive`), a name that is all digits
  and the source row id (no export holds it) are not looked for. Project, branch, machine, session and
  subject names and the computer's own names are looked for as before, and a project name inside an
  editor or a branch name in a user agent is still refused. `privacy export` of one project of that
  account now passes; the whole account is still refused on 6 project names that are also ordinary
  words. The blind spot that comes with it is in docs/privacy.md.

### Dashboard

- **A gap is drawn only inside a session** (T050c): longer than the engine's timeout and at most the
  session threshold. On a subject of weeks every night was a gap and the timeline's lane was a wall of
  orange. The legend and the summary line say it.
- The runs table puts what an engine lost on one line each (T049b).
- Accessibility (T093): axe-core finds no violation of WCAG 2.2 level A or AA on the overview (with
  the session table and a session's detail open), the runs view and the cohort view, in both themes,
  in the app and in the built demo, and none on the reviewer report and the cohort index
  (`web/e2e/a11y.ts`, `tests/report/test_browser.py`). A link at the top skips to the view, there is
  one focus ring that shows on every control, including the chosen view and the chosen session, a
  chosen session's heading takes the keyboard, a table too wide for its box can be scrolled by the
  keyboard, link text and the dark theme's error colour reach 4.5 to 1, and every table has a name,
  the timeline's and the days' beside the name of their chart. axe also checks the demo's dashboard.

### Continuous integration

- Four jobs join the CI file: `detect` (installs with neither the dev group nor the extra and checks that
  fitting says how to install it, then with the extra), `schemas`, `accessibility` (the axe tests in a
  browser) and `demo` (builds the static site and opens it). `tests/test_ci.py` reads each; none has
  run on GitHub, since the repository has no remote.

### Performance

- A subject of 10,000,000 heartbeats now goes through every command and endpoint that reads it
  (`docs/architecture.md` section 5 has the machine, the three shapes of data and each time).
  `heartline features export` computes the sessions a slice at a time, where one query ran out of
  memory after five minutes (38 s now), and `/api/features` computes only the session it is asked for
  (10 s). The session report and `/api/sessions` take half the time (28 s to 14 s), all the flags and
  `/api/flags` a fifth (67 s and 74 s to 15 s and 12 s), and `heartline report` 189 s to 79 s.
- Importing a `wakatime-cli` file is six times faster: 1,000,000 rows in 59.5 s (16,800 rows a
  second) where the user agent was parsed again for every row (365 s).
- At that size the feature export now finishes inside 1 GB of memory (it ran out of memory at 3 GB
  before) and takes 35 s instead of 46 s at 6 GB, the redacted export takes 98 s instead of 150 s and
  writes the same files byte for byte, and `heartline report` takes 71 s instead of 79 s.
- Memory at that size: DuckDB uses what its limit gives it as cache, so a peak is the limit and not the
  need. The report and the redacted export finish inside 2 GB and the feature export inside 1 GB, only
  slower (`docs/architecture.md` section 5 has each stage at several limits).

### Report print style

- In print and under forced colours the report's engine figure draws the time an engine loses as an
  outline beside the solid credited time (blue and orange had differed by colour only, which a grey
  print loses). A style rule in the page's own block, with no `url()`, so the page's safety tests are
  untouched; a browser test measures the paint in print, forced colours and on screen, and the
  screenshots were looked at once.

### Subjects

- `heartline subjects copy --project NAME --from SUBJECT --to SUBJECT` copies the heartbeats of one
  project of a subject into a subject of its own, so that every engine, session, flag and report can
  answer about one project (`--json` prints `heartline.subjects-copy/1`). The source is not changed,
  the rows keep every column but `seq` (new, in the source's order), the dedupe key (the one an import
  into the target makes) and the import, and running it again adds nothing. Before, the same needed
  hand-written SQL. `docs/cli.md` "One project at a time" says what the copy's credit is
  (Hackatime's grouped credit of the project, a test holds that) and that `cohort` counts a copy as a
  subject.

### Changed

- `heartline days --as-of` reads a date or a time with no offset in `--tz`, as `--since` and `--until`
  do. Before, it read it as UTC.

## [0.1.0] (never published; part of 1.0.0)

The first working version, kept here because the sections above build on it. Everything below was new. Where a claim rests on something that could not be checked
against real data, the page it points to says so.

### Import

- `heartline import` reads five formats: a Hackatime export, a Hackatime API listing, a WakaTime data
  dump (with an optional user-agents file), the JSON of `wakatime-cli --print-offline-heartbeats`, and
  the files `heartline synth` writes. A zip, a gzip or plain JSON, detected from the first bytes.
- Rows are validated one by one. A row that fails is stored with its position and every reason, never
  dropped and never a crash. A second import of the same file inserts nothing; two sources that cover the
  same hours under one subject are refused unless `--allow-overlap`.
- `heartline inspect stats|head|rejects` and `heartline db init|info`.
- The user agent of a heartbeat is parsed as Hackatime's own parser does, for the editor, the operating
  system and the AI model.

### Duration engines

- Three engines, each labelled with how sure we are of it: `hackatime` (Hackatime's own SQL, copied from
  its source, gives the same totals on every input tested), `wakatime` (documented, not checked against
  the server) and `wakapi` (ported from its Go code).
- `heartline durations` (grouped by project, language, day and more, with scopes and a window),
  `durations compare A B` (why two engines differ, heartbeat by heartbeat), `heartline days` (daily totals
  and the streak as Hackatime counts them) and `heartline verify` (against a server's listing, or an
  export's own total, within a stated bound).

### Sessions

- `heartline sessions` (credit per engine inside each session), `heartline breakdown` (two attributions,
  with a line saying what the split lost) and `heartline gaps` (a histogram and the longest gaps).

### Claude Code transcripts

- `heartline transcripts predict` reads a directory of Claude Code transcripts and stores the heartbeats
  the plugin should make from them, following the rules in `docs/claude-parser-rules.md`.
- `heartline runs load|validate` saves labelled runs and compares predicted heartbeats with observed ones.
  The comparison has only been run on synthetic data: no real export was available.

### Features and flags

- 33 per-session features (timing, prompts and tokens, entity switching, time of day) in SQL, exported
  to Parquet by `heartline features export`, redacted by default, with run labels and a split by run.
- Ten explainable flags, each with what else could explain it, thresholds in a TOML file and a
  Markdown or JSON report that does not change between runs. Flags are evidence and not verdicts. The
  default thresholds are judgement, not measured.

### Interfaces

- A single set of options (`--db`, `--subject`, `--tz`, `--json`) for every command, one `error:` line
  and exit status 1 for a bad input.
- `heartline serve`: a read-only local API and a dashboard (overview, a zoomable timeline, a session's
  flags and features, a runs view), served from the package.

### Privacy

- `heartline privacy init|export|scan`: pseudonyms keyed by a secret salt, paths kept in shape, time
  shifted by whole weeks, a leak scan that blocks an export that fails it. Pseudonymised is not
  anonymous, and `docs/privacy.md` says what stays identifying.

### Shipping

- `heartline synth`: made-up Hackatime exports of three profiles (`human`, `autonomous`, `prompted`),
  marked as synthetic inside the file and stored as such.
- A wheel that carries the dashboard, a CI workflow (not yet run on GitHub), a Postgres job that checks
  Hackatime's SQL on a real Postgres (not yet run), this documentation site and a user guide whose
  commands are run by the test suite.

### Known limits

- No real Hackatime export, WakaTime dump or transcript had been used when 0.1.0 was written: every
  fixture is synthetic. A later version ran one real Hackatime export (aggregates only); no WakaTime
  dump or API listing has been. `docs/architecture.md` section 11 lists what is unverified and what
  would settle it.
- The license is not chosen, so the package carries none.
