# Command line

How `heartline` behaves as a program: the four options every command shares, which value wins when they are given twice, what `--json` prints, and what an error looks like. What each command computes is in its own page: [durations.md](durations.md), [sessions.md](sessions.md), [breakdown.md](breakdown.md), [gaps.md](gaps.md), [flags.md](flags.md), [features.md](features.md) and [transcripts.md](transcripts.md). Written by T045.

## The four shared options

| option | meaning | default |
|---|---|---|
| `--db PATH` | the DuckDB file | `$HEARTLINE_DB`, then `./heartline.duckdb` |
| `--subject NAME` | whose heartbeats | the only stored subject; `inspect` shows every subject; `import` labels its rows `default`; `transcripts predict` must be given one |
| `--tz ZONE` | the zone times are shown in, and in which a bare date is read | `UTC` |
| `--json` | print JSON instead of tables | off |

They can be given before the command name, once for everything that follows, or after it, for that command alone:

```text
$ heartline --tz Asia/Kolkata durations --group-by day
hackatime (reference-sql), timeout 120 s, subject demo
Every gap between consecutive heartbeats earns the lesser of the gap and the timeout, so a long gap
still earns the timeout. The totals, grouped or not, match Hackatime's own queries, copied from its
source, on every input tested.
┌────────────┬────────────┬──────────┬───────────┐
│ heartbeats │ credited s │ server s │ lost s    │
├────────────┼────────────┼──────────┼───────────┤
│ 11         │ 750.000    │ 750      │ 12900.000 │
└────────────┴────────────┴──────────┴───────────┘
┌────────────┬────────────┬────────────┬──────────┬───────────┐
│ day        │ heartbeats │ credited s │ server s │ lost s    │
├────────────┼────────────┼────────────┼──────────┼───────────┤
│ 2023-11-14 │ 11         │ 750.000    │ 750      │ 12900.000 │
└────────────┴────────────┴────────────┴──────────┴───────────┘
Gaps are measured inside each group, so the groups do not add up to the total. Days are in
Asia/Kolkata, and a gap across midnight is credited to no day.
```

`heartline durations --group-by day --tz Asia/Kolkata` prints exactly the same (a test compares the two for every command that reports).

### Which value wins

From the strongest:

1. The option after the command name.
2. The option before it.
3. `HEARTLINE_DB` (for `--db` only).
4. The default.

The root reads `HEARTLINE_DB`, not the commands, so that `heartline --db a.duckdb inspect stats` is not overridden by a variable left in the shell. A root option a command has no use for is ignored, and `--json` is ignored by the commands that write (`db init`, `runs load`, `transcripts predict`, `features export`, `privacy init`, `privacy export`, `synth`), which have only a one-line summary to print, and by `serve`, which runs until it is interrupted. The table says which command takes what; a test builds it from the command tree and fails when it is out of date.

<!-- cli:start -->
| command | `--db` | `--subject` | `--tz` | `--json` |
|---|---|---|---|---|
| `breakdown` | yes | yes | yes | yes |
| `cohort flags` | yes |  | yes | yes |
| `cohort outliers` | yes |  | yes | yes |
| `cohort table` | yes |  | yes | yes |
| `days` | yes | yes | yes | yes |
| `db info` | yes |  |  | yes |
| `db init` | yes |  |  |  |
| `demo build` |  |  |  |  |
| `demo snapshot` |  |  |  |  |
| `detect evaluate` | yes |  | yes | yes |
| `detect explain` |  |  |  |  |
| `detect fit` | yes |  | yes |  |
| `detect score` | yes | yes | yes | yes |
| `durations` | yes | yes | yes | yes |
| `durations compare` | yes | yes | yes | yes |
| `features export` | yes | yes | yes |  |
| `flags` | yes | yes | yes | yes |
| `gaps` | yes | yes | yes | yes |
| `import` | yes | yes |  | yes |
| `inspect head` | yes | yes |  | yes |
| `inspect rejects` | yes |  |  | yes |
| `inspect stats` | yes | yes |  | yes |
| `privacy export` | yes | yes |  |  |
| `privacy init` | yes |  |  |  |
| `privacy scan` | yes | yes |  | yes |
| `report` | yes | yes | yes | yes |
| `runs` | yes |  | yes | yes |
| `runs load` | yes |  |  |  |
| `runs validate` | yes |  | yes | yes |
| `schema` |  |  |  |  |
| `serve` | yes |  |  |  |
| `sessions` | yes | yes | yes | yes |
| `subjects copy` | yes |  |  | yes |
| `synth` |  |  |  |  |
| `transcripts predict` | yes | yes | yes |  |
| `verify` |  |  |  | yes |
<!-- cli:end -->

The four `detect` commands are the agent-session classifier baseline (an experimental classifier trained on synthetic data, [model-card.md](model-card.md)). `detect evaluate` and `detect fit` take a Parquet table from `features export --runs` or, when none is named, every subject of `--db` (each labelled by its subject's label, `--labels FILE` to give them); `evaluate --model logistic|tree --folds K --features default|all --group subject|run_id --positive LABEL --seed N --shuffles N --no-importance --no-checks --out FILE` prints the held-out numbers with the seven leakage checks beside them (Markdown, or the `heartline.evaluation/1` document with `--json`), and `fit --out MODEL.json` writes a model file. `detect score MODEL.json --subject S --threshold SECONDS --top N --limit N` gives every session of a subject the probability the model file assigns (`heartline.scores/1` with `--json`) and what moved it; `detect explain MODEL.json` writes the file in words and, like `verify`, opens no database. `evaluate` and `fit` need scikit-learn, the optional extra `detect`, and say how to install it with exit status 1 when it is missing; `score` and `explain` read the model file with the standard library and pydantic and run without it. Every output says that the baseline is trained on invented data (a placeholder) and the ones about a subject that a score is not a verdict.

`demo build [--out DIR] [--public]` builds the static demo (a dashboard, a sample report and the documentation over synthetic data, [demo.md](demo.md)) into one folder, `build/demo` by default (`--public` builds the copy for a public site: its documentation is the user guide and the reference pages only, and the build fails if a file of the folder holds a personal or internal marker), and `demo snapshot --out DIR` writes the dashboard's `demo-data.js`; neither opens a database of yours or takes the shared options, and `demo build` runs from a checkout of the repository and refuses a folder that holds anything but an earlier build.

`schema [NAME] [--list]` prints the JSON Schema of one document (`heartline schema days`) or lists them all with their major versions and sources (docs/schemas.md); it reads files packed with the program and opens no database.

The three `cohort` commands read every subject in the database, so none takes `--subject` (a root `--subject` is ignored by them); they take `--tz` and `--json`, and `--workers N` reads N subjects at once (1 by default; the result is the same whatever N is), and they are described in [cohort.md](cohort.md). `verify` reads the file it is given and never opens the database: `heartline verify FILE --db X` is a usage error (exit status 2) that says so, where the root `--db` before the command is ignored as for any command that has no use for it. `synth --out FILE` writes a synthetic Hackatime export for tests and demos (`--profile`, `--days`, `--seed`, `--start`, `--overwrite`) and takes none of the shared options either: it opens no database, and a file is never replaced without `--overwrite`. The file says it is synthetic in its `export_info`, so `heartline import` stores it with `source_format = synthetic` (docs/synthetic.md). `inspect rejects` selects by import, not by subject. `privacy init` takes `--db` only to find the folder the salt goes in (`heartline.salt` beside the database) and does not open it; it also takes `--salt-file` (or `HEARTLINE_SALT_FILE`) to put the salt elsewhere. `privacy export OUT` writes one subject's heartbeats redacted (`OUT` ends in `.parquet` or `.json`, and an `OUT.report.json` goes beside it, so `out.parquet` and `out.json` have two) with the salt `privacy init` made; `--raw` writes them as stored, needs no salt and prints a warning line; `--subject-label` replaces the subject's pseudonym and `--keep-branch` (repeatable) adds branch names to those left as they are; `--shift-weeks N` moves every time by whole weeks (an error, before anything is written, when a time would leave the range heartline reads) and `--whole-seconds` cuts every time to a whole second, and the output and the report say that the times changed and never by how many weeks; `--raw` refuses all four. It opens the database read-only and refuses to replace a file without `--overwrite`. **Before it writes anything it scans the redacted rows** for what must not get out (the names the database holds for the subject, this computer's user and host name, and the shapes of email and IP addresses, user folders, keys, long tokens and URLs with a query string), and a hit is an `error:` line that names the column and the kind and never the value, with no file and no report written; `--raw` is not scanned. `privacy scan FILE` runs the same two passes on any Parquet or JSON file: exit status 0 when clean, 1 when it found something (`--json` has the hits); with `--db` (and `--subject` when it holds more than one) the stored names are looked for, and without a database the output says that stored names were not checked. `features export OUT` is redacted the same way unless `--raw`: the subject and the run ids become pseudonyms, `--shift-weeks` and `--whole-seconds` move `start_time` and `end_time` only (the features are computed from the stored heartbeats), the table is scanned before it is written, and the report is `OUT.report.json` beside it; `--raw` writes the table as stored and refuses `--subject-label`, `--shift-weeks` and `--whole-seconds`. `report --out PATH` writes the reviewer's report of one subject as `--format html`, `md` or `both` (the default), two files side by side: `PATH` is an existing folder (`report.md` and `report.html` go in it) or a file whose name the other one shares (`mine.md` gives `mine.md` and `mine.html`, and a suffix that is not one of the formats asked for is an error); every file is checked before any is written, an existing one needs `--overwrite`, and `--json` prints the report instead of, or as well as, writing it. Without `--redact` both files are raw: they name projects, files and machines, and open with a notice that says so. `report --redact` builds the report from the subject's redacted export read back (`--salt-file`, `--subject-label`, `--keep-branch`, `--shift-weeks` and `--whole-seconds` as for `privacy export`, each an error without `--redact`; the salt must exist), scans every string of the result that the data can reach and writes nothing on a hit, and its files open with a notice that names the salt's id and the options instead (docs/privacy.md, "Reports"). `--project`, `--since`, `--until` and `--as-of` are given in the stored subject's terms (a real project name, real times) and are moved into the export's; after the files it prints how many strings its scan checked. `report --all --out DIR` writes the report of every subject, as `report-<name>.html` and `.md`, and `index.html` and `index.md` that list the subjects with a link to each, into the folder `DIR` (made when it does not exist; its parent must); `--sort` puts the index in the order of one flag id or one column of `cohort table` (by name when left out), and `--all` refuses `--subject`, `--json` and, with `--redact`, `--subject-label`, and `--sort` is an error without `--all`. The sort, the folder, every file name and the salt are checked and every report built (and scanned, redacted) before the first file is written, so an error leaves nothing behind (docs/cohort.md, "A folder of reports").
## One project at a time

The engines, sessions, flags and the report all work on a subject, and a reviewer's question is often about one project in an account that has many ("this project claims 40 hours"). `subjects copy` makes that subject: it copies the heartbeats of one project of a subject into a subject of its own, and every command then takes the new name as `--subject`.

```text
heartline subjects copy --project NAME --from me --to me-NAME --db real.duckdb
heartline durations compare hackatime wakatime --subject me-NAME --db real.duckdb
```

- **The rows are copied, not moved or changed.** The source subject keeps every row. A copied row has every column the source row had but three: a new `seq`, handed out in the order of the source's `seq` (so that two heartbeats at one instant keep the order the engines break the tie in), the dedupe key it has in the new subject (so that importing the same file into the new subject adds nothing), and an `import_id` that points to a new `imports` row with the format `subject-copy`, the counts, and `{"copied_from": {"subject": ..., "project": ...}}` in its `meta`.
- **The project name is matched exactly**, case included. A name that matches nothing, a subject with no rows and a target equal to the source are `error:` lines with exit status 1 and change nothing (the copy is one transaction). Rows with no project cannot be copied this way.
- **It can be run again.** A row the target already has is not added a second time, so a second run reports `inserted 0` and the same number as `duplicate`; and a second `--project` into the same `--to` makes a subject of both projects.
- **What the copy's credit is.** The copy is what an import of only that project's rows would have given, so no heartbeat of another project is in the way of a gap: Hackatime's credit of the copy equals the project's row under `breakdown --by project --attribution group` on the source (a test holds that), which is Hackatime's `duration_seconds` with a group (R2, [breakdown.md](breakdown.md)). It is not the `owner` row, which gives a gap between two projects to the project of the later heartbeat ([breakdown.md](breakdown.md)); the two differ whenever the project's heartbeats are interleaved with another's, and each answers a different question.
- **`cohort` counts the copy as a subject**, beside the one it came from, so a database that holds copies makes a cohort in which the same hours appear twice. When the cohort of the real subjects matters, make the copies in a plain file copy of the database.

`--json` prints `heartline.subjects-copy/1` ([schemas.md](schemas.md)): the source, the target, the project, the import's id, the rows read, inserted and duplicate, and the first and last time. The command needs a database that exists and takes no `--subject`: `--from` is required, because the root's `--subject` names whose heartbeats a command reads and this one reads from one subject and writes to another.

## JSON

`--json` prints one JSON document on stdout and nothing else, so it can be piped. Times are epoch seconds, as a float. A path or a date that JSON has no type for is its text. Warnings and errors go to stderr, so that stdout stays JSON, as `heartline import --json` does:

```text
$ heartline inspect head --limit 2 --json
{
  "schema": "heartline.inspect-head/1",
  "rows": [
    {
      "time": 1699952400.0,
      "category": "coding",
      "type": "file",
      "entity": "/src/app.py",
      "project": "demo",
      "editor": null,
      "source_format": "wakatime-cli-json"
    },
    {
      "time": 1699952430.0,
      "category": "coding",
      "type": "file",
      "entity": "/src/app.py",
      "project": "demo",
      "editor": null,
      "source_format": "wakatime-cli-json"
    }
  ]
}
```

## Tables and the width of the window

A table is drawn at the width of the window: 80 columns when the output goes to a file or a pipe, or whatever `COLUMNS` says. heartline never cuts a value to make a table fit. Text wraps at its spaces, and a table in which some value is still wider than the room left for it (a time, a number or a path) is printed one block per row instead: each line is a column's name and the whole value, a blank line between rows. A table that fits is drawn as a table, so the same command prints a table in a wide window and blocks in a narrow one, with the same values (`--json` has the same again). The decision is made by `Listing` in `commands/render.py`, which every command's table goes through: it draws the table at the window's width and, only when that drawing has an ellipsis (the mark Rich ends a cut cell with), once more at a width nothing can be cut at, and uses blocks when the two differ in anything but spaces and the box. The sentences printed under a table are wrapped by `note()` in the same module, to the window and at most 100 columns wide, one sentence to a line where they are short, so none breaks in the middle of a sentence at a width the source chose and none ends with the space that Rich leaves at the end of a line it wraps. A column of times (`table(..., nowrap=(...))`) never wraps at the space between a date and a clock time, so a table that cannot hold one whole is blocks too (`import` at 80 columns). Every heading and sentence a command prints goes through the same rule, whoever prints it: `console()` is a `Terminal`, which wraps a plain sentence with `textwrap` and not with Rich, and a table's title is not padded to the table's width, so **no line of a command's output ends in a space** at any width (`tests/commands/test_narrow.py` and `tests/test_guide.py` check it at 40, 80 and 129 columns; Typer's own usage and error panels are not covered). The guide's examples are captured at 130 columns, [the guide's tour](guide/index.md) says which of them are blocks.

## Characters the output cannot hold

Output that goes to a pipe or a file is written in the machine's encoding, and on Windows that is the ANSI code page (cp1252 in the United States and western Europe), which has no byte for a project called `🚀 launch` or a file in a folder named in Japanese. heartline prints `\U0001f680` for a character the encoding cannot hold and everything else as it is, so such a name is never a crash halfway through a table (`plain()` in `commands/render.py` writes the escape before the table is laid out, so the columns stay in line, and `UserErrorGroup.main` in `commands/group.py` is the net for anything printed another way; `tests/commands/test_output_encoding.py`). The files that `report` writes are UTF-8 whatever the console is, and `--json` is ASCII; to print the names themselves, set `PYTHONUTF8=1` (or `PYTHONIOENCODING=utf-8`) before the command.

## Names with control characters

A name from the data is shown as text and never as instructions to the terminal: a project called `\x1b[2J` would clear the screen of whoever reads the table, so each control character of a name (the C0 and C1 ranges and DEL, a tab included) is printed as its escape, `\x1b` or `\t`, and a line break is kept ([robustness.md](robustness.md), "Names are shown as text"). The report's Markdown and HTML files do the same, and `--json` escapes them as JSON does. Every name a command prints goes through `plain()` in `commands/render.py`; `tests/commands/test_control_characters.py` fails when a command prints one raw.

## Errors and exit status

| status | meaning |
|---|---|
| 0 | it worked |
| 1 | an error a user can cause, printed as one `error: ...` line on stderr; also `verify` finding a difference, which says so |
| 2 | a command line Click cannot read: an unknown option, a missing argument, a value of the wrong kind. It prints its usage message |

```text
$ heartline sessions --tz Nowhere/Land
error: unknown time zone 'Nowhere/Land', use a name such as Asia/Kolkata
```

Status 1 covers a bad value (an unknown zone, engine, scope, flag or subject), a file that cannot be read, and a database that cannot be opened: a file that is not DuckDB, a folder, a path whose folder does not exist (the line says `its folder does not exist, create it first`; heartline never makes the folder, so a mistyped path does not leave a new one behind), a database another process holds (the line adds `Another process has it open: an import that is still running, or heartline serve when this command writes`: `serve` opens the file for reading, so the commands that read run beside it and only one that writes, `import` for one, cannot). A `ValueError` or an `OSError` from anywhere under the root becomes that line (`commands/group.py`); the database errors are caught where the file is opened (`commands/opening.py`), because there it is known to be the user's mistake. Anything else is a bug in heartline and keeps its traceback.

Every command that takes `--tz` refuses an unknown zone, `durations` and `breakdown` included (they accepted one silently before T045, because the library only looks at a zone when a grouping needs it).

### A window or a scope that selects nothing

A `--since` after the data, or a `--scope` that none of the heartbeats is in, is not an error, but a table of zeros that reads as "no time" would hide the mistyped year. `sessions`, `gaps`, `breakdown`, `durations`, `durations compare`, `flags`, `report` (one subject) and `features export` print one warning line on stderr first, with the status still 0 and the output still coming:

```text
warning: subject demo has 11 heartbeats (2023-11-14 09:00:00Z to 2023-11-14 12:47:30Z) and none is in the window since 2023-11-15 00:00:00Z, so there is nothing to show.
```

The line gives the window and the scope as they were read (times in UTC, so `--since 2023-11-15 --tz Asia/Kolkata` is `2023-11-14 18:30:00Z`) and what the subject does have. The count is made with the narrowing the engines use (`durations/scoped.py`), so the two cannot disagree. A run with no `--since`, `--until` or `--scope` does not look. `--json` keeps stdout to the JSON document; the warning is on stderr. `days` has no window, and an unknown scope is the engines' own error (status 1).

The commands that read every subject, `cohort table`, `cohort outliers`, `cohort flags` and `report --all`, put a row or a report in front of the reader for each subject whatever the window leaves of it (zeros that read as no time, and in `cohort flags` as "no evidence"), so they say it for the cohort. When no subject has a heartbeat in the window the line is the one above with the cohort for its subject (`the 2 subjects have 39725 heartbeats (2024-01-01 00:32:52Z to 2024-01-07 23:59:54Z) and none is in the window since 2025-01-01 00:00:00Z, so there is nothing to show.`; a database with one subject is worded as above), and when only some have none it names them, five at most:

```text
warning: 1 of 2 subjects has no heartbeat in the window since 2024-01-05 00:00:00Z: human.
warning: 7 of 8 subjects have no heartbeat in the window since 2023-11-21 00:00:00Z: s0, s1, s2, s3, s4 and 2 more.
```

## Adding a command

Declare `--db`, `--subject`, `--tz` and `--json` with the shared annotations from `commands/options.py` under the parameter names `db`, `subject`, `tz` and `as_json`, and the root hands the commands their values with no wiring. Raise a `ValueError` for a bad value, or call `fail(message)` from `commands/render.py`. `tests/commands/test_globals.py` walks the whole command tree and fails a command that spells one of the four differently, that reads `HEARTLINE_DB` itself, or that reports without `--json`.

Register it in `cli.py` with a `rich_help_panel`: `heartline --help` shows the commands in boxes (the way in first: `synth` and `import`; then reading the hours, reporting and comparing, data and privacy, and the AI agent commands), a box where its first command is registered, and a test fails for a command that is in none. In a box the commands that are not groups come before the groups, each in the order of its line in `cli.py`.
