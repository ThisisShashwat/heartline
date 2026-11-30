# Privacy

heartline reads heartbeats, which name your projects, your files, your machines and the hours you work. This page says what leaves your machine when you export, what is done to it first, what is **not** hidden, and what you must never send to anyone. Every statement here is about the code as it is, and `tests/privacy/test_doc.py` fails when the tables, the lists and the examples on this page stop matching it. The design and the reasons are in [architecture.md](architecture.md) section 9 and [decisions.md](decisions.md).

## What it protects, and what it does not

Data leaves your machine in four ways: a **heartbeat or feature export** you share with a reviewer or a person training a model, a **report** (`heartline report`) you send to a reviewer, a **screenshot of the dashboard**, and a **fixture committed to a repository**. heartline protects the first, the second when you ask for it (`--redact`, see "Reports"), and the third only if you do not take the screenshot of your own data: the dashboard shows what is stored, names included, and so does anything copied out of `heartline inspect` and a report made without `--redact`. Fixtures in this repository are synthetic and say so.

It does **not** protect the DuckDB file. The database keeps raw data on purpose (redaction happens at the export boundary, never in place, and the `privacy` package never updates or deletes a stored row), the dashboard binds to `127.0.0.1` and has no login, and `heartline serve` warns when you point it elsewhere.

**Pseudonymised is not anonymous.** A pseudonym hides a name. It does not hide *when* you work, how often you save, how deep your folders go, which file types you touch, which editor and plugin versions you run, or that two exports are yours. Someone who knows you can recognise the pattern. See "What stays identifying" below.

## Sharing safely

```bash
heartline privacy init                                    # once, keeps the salt beside the database
heartline privacy export shared.parquet --subject-label person-7 --shift-weeks 52 --whole-seconds
heartline features export features.parquet --subject-label person-7 --shift-weeks 52
heartline privacy scan shared.parquet --db heartline.duckdb   # a second look at the file itself
heartline report --redact --subject-label person-7 --shift-weeks 52 --out review.md   # review.md and review.html, no names
```

1. **Run `privacy init` once.** It writes `heartline.salt` (32 random bytes as hex) beside the database, refuses to replace one that exists, and does not open the database. Back it up somewhere private: a new salt cannot reproduce the pseudonyms of an old export.
2. **Export.** `privacy export` and `features export` are redacted unless you pass `--raw`. Give a `--subject-label` that is a code (`person-7`) and not a name: a label you choose is yours and the scan leaves it alone. Add `--shift-weeks` and `--whole-seconds` if the exact times are not needed.
3. **Read the report** beside the file (`shared.parquet.report.json`). It names no original value. Check `scan.hits` is `0` and that the columns you expected changed (in a heartbeat export's report, `changed` is the number of rows that differ from what is stored).
4. **Scan the file** with `privacy scan` if it travelled through anything else first. A hit exits 1 and names the column and the kind, never the value.
5. **Send the file and its report. Nothing else.**

**What the person you send it to does with it.** `heartline import shared.parquet` reads the file back as heartbeats (format `heartline-export`, docs/formats.md), under a subject of their choosing, and every command works on it: the credit of the three engines, the sessions and the 33 features come out the same as on the data it was made from, which the invariance tests check. The rows keep the format they were read from, the pseudonyms and the shifted times are what the file holds, and the report beside the file is kept with the import.

An export that the scan objects to is not written: you get an `error:` line, no file and no report, and there is no override. Rename the label, add `--keep-branch`, or look at your data.

## What never to share

- **`heartline.salt`.** Without it a pseudonym cannot be turned back into a name. With it, anyone can check a guess ("is the project `acme-billing`?") by computing its pseudonym, and project and file names are easy to guess. `privacy init` says this when it writes the file. On Windows the file mode is not enforced, so any account that can open the folder can read it. The report's `salt_id` (the first 8 hex characters of the salt's SHA-256) is safe: it only tells you whether two exports were made with the same salt.
- **A `--raw` export.** It is the stored rows, `subject`, `dedupe_key` and every name included, and the command prints a warning for that reason. A raw feature table has the subject and the absolute times.
- **The DuckDB file**, and any copy or backup of it. It holds raw heartbeats, the file names and SHA-256 sums of what you imported (`imports`), the rows that failed to parse with their raw text (`rejects`) and the saved runs (`runs`).
- **A report made without `--redact`.** It is raw: project, file and machine names are in its text, and it says so in its first lines.
- **A cohort file** (`heartline cohort table --out FILE`, or the `--json` of any `cohort` command). It has one row per subject and the subject column holds the names as stored; the numbers in it are summaries, but a name next to a count of hours is still about a person. The command says so when it writes the file. There is no redacted form yet: send the per-subject files that `privacy export` and `features export` redact, or import the subjects under codes and not names.
- **A screenshot or copy of the dashboard or of command output** on raw data.

The same salt makes the exports of one person linkable to each other, which is what you want when you send several. It also links across people: the pseudonym of a name does not depend on whose heartbeats it came from, so two subjects who worked in a project of the same name get the same pseudonym under one salt. Use a salt per audience if that matters, and look at the `salt_id` in each report.

## What each column becomes

Every column of `heartbeats` has one class (declared in `privacy/fields.py`; a test fails when a column has none), and every export gives it one treatment. **Identifying** columns are pseudonymised or dropped. **Quasi-identifying** ones and **structural** ones are kept as stored. The other three tables (`imports`, `rejects`, `runs`) are classed too, so that a new export cannot forget them, but no export writes them: the labelled feature export reads from `runs` only the run id (pseudonymised), the run's `mode` (the label) and `wakatime_cli`.

<!-- columns:start -->
| column | class | treatment |
|---|---|---|
| `seq` | structural | kept |
| `subject` | identifying | pseudonymised |
| `import_id` | structural | kept |
| `dedupe_key` | identifying | dropped |
| `source_format` | structural | kept |
| `source_row_id` | identifying | dropped |
| `time` | quasi-identifying | kept |
| `created_at` | quasi-identifying | kept |
| `origin` | structural | kept |
| `entity` | identifying | pseudonymised |
| `type` | structural | kept |
| `category` | structural | kept |
| `project` | identifying | pseudonymised |
| `branch` | identifying | pseudonymised |
| `language` | structural | kept |
| `editor` | quasi-identifying | kept |
| `operating_system` | quasi-identifying | kept |
| `machine` | identifying | pseudonymised |
| `user_agent` | quasi-identifying | reduced |
| `is_write` | structural | kept |
| `lineno` | structural | kept |
| `lines` | structural | kept |
| `cursorpos` | structural | kept |
| `line_additions` | structural | kept |
| `line_deletions` | structural | kept |
| `project_root_count` | structural | kept |
| `dependencies` | identifying | pseudonymised |
| `ai_model` | quasi-identifying | kept |
| `ai_session` | identifying | pseudonymised |
| `ai_subscription_plan` | quasi-identifying | kept |
| `ai_input_tokens` | structural | kept |
| `ai_output_tokens` | structural | kept |
| `ai_cached_input_tokens` | structural | kept |
| `ai_prompt_length` | structural | kept |
| `ai_line_changes` | structural | kept |
| `human_line_changes` | structural | kept |
<!-- columns:end -->

`time` and `created_at` are kept unless you pass the time options (below). A NULL stays NULL in every column. `dedupe_key` is an unsalted MD5 over the identifying fields, so a guess can be checked against it, and `source_row_id` is the source's own row id: both are left out of the file.

**The feature table** (`heartline features export`) has four treated columns and keeps the rest: `subject` is the label or its pseudonym, `run_id` (in a labelled export) is a pseudonym **always**, because a run id is a start time and would undo a shift, and `start_time` and `end_time` follow the time options. The features, `session_id`, `label`, `wakatime_cli` and the version columns are as computed. The features are computed from the stored heartbeats and are not recomputed on shifted or cut times.

## How a value becomes a pseudonym

A pseudonym is `HMAC-SHA256(salt, namespace, NUL, value)`, its first 16 hex characters, behind a tag that says what kind of value it was. The namespace is the field, so the same text in two fields does not link, and the same text in one field always gives the same pseudonym, so a project is still one project and a file is still one file. Sixteen hex characters are 64 bits, which puts the chance that any two of a million distinct names collide at about 3 in 100 million.

<!-- tags:start -->
| field | tag |
|---|---|
| `project` | `proj-` |
| `branch` | `br-` |
| `machine` | `mach-` |
| `ai_session` | `sess-` |
| `source_row_id` | `row-` |
| `run_id` | `run-` |
| `dependency` | `dep-` |
| `subject` | `subject-` |
| `segment` | `seg-` |
| `extension` | `ext-` |
| `domain` | `dom-` |
| `entity` | `ent-` |
| `user_agent` | `ua-` |
<!-- tags:end -->

With the demonstration salt `000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f` (never use a salt like it), `tests/privacy/test_doc.py` checks these:

<!-- examples:start -->
| what | before | after |
|---|---|---|
| a file | `/home/alice/work/acme-billing/src/app.py` | `~/seg-ec58931219187791/seg-0e17a8e60b69389d/seg-65665b554d4d47c1/seg-c1e5a5f0e5203bc4.py` |
| a file on Windows | `C:\Users\bob\site\index.html` | `~/seg-1a526fd26e14fd52/seg-532d4e67e585486d.html` |
| a URL | `https://intranet.acme.example/wiki/secret?token=abc` | `dom-a7bacb61073b3084` |
| a project | `acme-billing` | `proj-e356530fd14f6534` |
| a branch | `feature/invoices` | `br-11ad730403d5d142` |
| a branch on the allow-list | `main` | `main` |
| a machine | `alice-laptop` | `mach-933a20ea7aee39dd` |
| the subject | `me` | `subject-507c3abf3935e2c2` |
| a run id | `20231114T085955Z` | `run-4f63bc88e316fbd9` |
| a user agent | `wakatime/v2.28.4 (windows-10.0.19045-amd64) go1.24.0 vscode/1.95.0 vscode-wakatime/25.0.0` | `wakatime/v2.28.4 (windows-amd64) vscode/1.95.0 vscode-wakatime/25.0.0` |
<!-- examples:end -->

**Paths** (`entity` of type `file` or `app`). The path is split on `/` and `\`, each directory and the stem of the file name become a `seg-` pseudonym, and the parts are joined with `/`. The **depth and the final extension survive**, which keeps file switching, returns to a folder and the mix of file types countable. A drive in front (`C:`) becomes `~drive`, and a home directory (`/home/<user>`, `/Users/<user>`, `C:\Users\<user>`, only when something follows the user name) becomes `~`, because the user name in it is the most identifying part of a path. `.` and `..` and empty parts stay. An extension is kept only when it looks like one, a dot and at most 10 letters or digits (`.py`, `.gz`); anything else (`.final-acme`) becomes `.ext-` and a pseudonym, since it can carry a project's name.

**URLs and domains** (`entity` of type `url` or `domain`) become their host alone, in lower case, as one `dom-` pseudonym. The scheme, user, password, port, path, query and fragment are dropped because they carry tokens and ids. No list of public suffixes is used. Any other type of entity (`event`) is one `ent-` pseudonym of the whole text.

**Branches.** `main`, `master`, `develop`, `dev` and `trunk` identify nothing and are kept, and `--keep-branch NAME` (repeatable) adds more. Hackatime's placeholder `<<LAST_PROJECT>>` is kept as a project.

**User agents** keep the wakatime-cli version, the operating system family and the architecture, and every `name/version` product (the editor and its plugin). The kernel and build numbers, the Go or Python runtime and any free text are dropped. The family and the architecture are read from fixed lists, never from the first word of the platform, which is a host name in some agents. An agent that is not a wakatime-cli one becomes one `ua-` pseudonym.

**What it costs the features.** The invariance tests (`tests/privacy/test_invariance.py`) show that a redacted export gives the same credit under every engine, the same sessions and the same 33 feature values as the data it came from. Three things do change them, each a golden test: two URLs of one host become one entity (2 distinct entities become 1), the same file name under two people's home directories becomes one file (2 become 1), and a shift across a daylight saving change moves the local hour (14:00 UTC on 4 November 2023 is 10:00 in New York, and on 11 November 09:00).

## The time options

Times are unchanged by default, because credits, gaps and time-of-day features need them exact. Two options reduce what they give away, and both apply to `time` and `created_at` (and to `start_time` and `end_time` of the feature table):

- `--shift-weeks N` adds `N` whole weeks, negative to move back. The weekday and every gap stay, and so does the local hour except across a daylight saving change. A shift that would take any time outside the range heartline reads (epoch seconds from 1,000,000,000 up to but not including 2,000,000,000) is an error and nothing is written.
- `--whole-seconds` cuts every time down to a whole second, the resolution of a Hackatime export. It moves each gap by less than a second, so credits change slightly (a test bounds Hackatime's by less than a second a gap). A cut file keeps its `source_format`, so a tool that expects fractions from that source may flag it.

**The report says that the times were shifted and never by how many weeks**, and so does the command's summary line: the number would let a reader undo the shift. Do not write it in the message you send with the file. Both options *reduce* fingerprinting, they do not remove it: the hours you keep and the order and spacing of what you did are still there.

## The leak scan

Before an export writes anything, the redacted rows are scanned in two passes, and a hit stops it. `heartline privacy scan FILE` runs the same two passes on any Parquet or JSON file. Pseudonyms are cut out of every value first, so what is matched is only the text no pseudonym explains.

**The literal pass** looks, without regard to case, for a name that must not get out: the stored subject, project, branch, machine and session values, each dependency, a URL's host, every directory name, file name and file stem of a path, and this computer's user name and host name. A branch the export keeps on purpose (`main` and the other default branches, and any you named with `--keep-branch`) is not looked for, and `privacy scan` takes the same `--keep-branch` so it can check an export made with it.

**What it does not look for** (T097: each of these was a false hit on a real account that stopped a harmless export):

- A name shorter than 4 characters, and **a name that is all digits**: a number names nobody, and a row id of four digits is inside the number of a flag's detail (T072a).
- **The source row id.** No export holds it (`source_row_id` is dropped), so there is nothing to find.
- The 38 folder names that are words of the trade (`src`, `tests`, `home`, `python`, ...; `COMMON_SEGMENTS` in `privacy/scan.py`).
- **A file or library name that is only a part of the words the export keeps** (`kept_words`): the values of the structural columns (a language, a category, an editor, an operating system, the AI model, the source format), the user agents as the export keeps them (the products and the platform) and the extensions of the entities. Every alphanumeric part of the name has to be inside one of those words, so a Python file called `claude` is no leak beside the editor `claude-code`, a library called `time` is none beside `wakatime`, and a folder called `claude-code-wakatime` is none beside the plugin's user agent. The redaction's own `~drive` stand-in is one of the words, so a folder called `drive` is no leak either.

**What is still looked for everywhere:** the subject, project, branch, machine and session names, a URL's host, an entity that is neither a path nor a host, a file or library name that is not part of a kept word, and the computer's own names. A project name inside an editor, a branch name in a user agent and a folder name left in an `entity` are refused (`tests/privacy/test_real_shape.py` plants each one).

**The blind spot, and why it is accepted.** The kept words are read from the data being exported, so a folder name that leaked into `language` is itself a word of `language`, and the scan does not see it: it cannot tell `time` in `wakatime` from `payroll` in `Payroll-DSL` (a test pins this). The names that identify somebody (project, branch, machine, session) are not exempted by any of this. **The other limit:** a project name that is also an ordinary word of those columns is still refused. On the author's whole account 6 project names are, so `privacy export` of the whole account stays refused while `privacy export` of project `heartline` alone passes (docs/export-check.md section 6; backlog T097b).

**The pattern pass** looks for the shape of something that identifies whatever its value:

<!-- patterns:start -->
- an email address
- an IPv4 address
- an IPv6 address
- a Windows user folder
- a home folder
- a WakaTime API key
- a long hex token
- a long base64 token
- a URL with a query string
<!-- patterns:end -->

A long hex token is 32 or more hex digits and a long base64 token 40 or more characters of that alphabet. These thresholds and the 4 character minimum are judgement, not measurements: no real export was available to tune them.

**What it cannot see.** A name of fewer than 4 characters. Anything in a numeric column. The user and host name are those of the machine running the export, which is not necessarily the machine the data came from. A name your `--subject-label` holds is yours, not a leak. And a false positive blocks the export, with no override.

## Reports

`heartline report` writes a reviewer's report as an HTML page and as Markdown. It is **raw by default**: it names the subject's projects, files and machines, and its first lines say so and say not to forward it. `heartline report --redact` writes one that can be sent.

<!-- report-options:start -->
- `--redact`: build the report from the redacted export instead of the stored rows
- `--salt-file`: the salt, as for `privacy export`
- `--subject-label`: the subject under a label you chose
- `--keep-branch`: a branch name to leave as it is, repeatable
- `--shift-weeks`: move every time by whole weeks
- `--whole-seconds`: cut every time to a whole second
<!-- report-options:end -->

The five options after `--redact` mean what they mean for `privacy export`, and are an error without it.

**How it is built.** Not by replacing names in the finished report. The subject is exported exactly as `privacy export` does it (the pseudonyms, the options and the export's own leak scan), the file is read back into a throwaway in-memory database by the importer that anyone who is sent it would use, and the report is built from that database like any other. The temporary folder is gone when the command returns. So **someone who is given only the export, runs `heartline import` on it and then `heartline report`, gets the same report**: the same two files byte for byte, less the notice at the top (`tests/commands/test_report_redacted.py` compares them), with the subject they chose in `--subject` set to the one the export wrote. Every number of it is the raw report's (`tests/report/test_redact.py`), except those of the `Source` section, which describes the one file that was read and not the files you imported.

**What it checks.** The text of the finished report is then scanned with the two passes of the leak scan, against the names stored for the original subject and this computer's user and host name. Every string of the report is scanned except those that the code writes and the data cannot reach: the engines' names and descriptions, the sentences that explain a difference, the flags' registered texts, the zone, the scope, the dates and the section of what the report cannot tell you (`FIXED` in `report/redact.py`; a test fails when the report model gains a text field that nobody has decided about). One hit and nothing is written: the error names the field (`detail`, say) and the kind, never the value, and there is no override. A stored name that is also a word of those fixed sentences (a project called `heartbeats`) is not looked for, since it says nothing by appearing in one; a name that only contains such a word still is. **A false hit is possible**: a flag's detail reads "0 of 41 heartbeats that say are writes", and a stored name of four letters or more that is inside a sentence of that kind and is no word of the fixed ones stops the report.

**The notice.** In place of the raw warning a redacted report opens with this one (`--shift-weeks` given, no label, only the default branches, and the salt of the examples above):

<!-- notice:start -->
> **Redacted report.** Project, file, branch and machine names are pseudonyms made with salt `630dcd29`, which is the salt's id and not the salt. Branches kept as they are: dev, develop, main, master, trunk. Every time was moved by whole weeks: the dates are not the real ones. Hours, gaps and the rhythm of the day are as they were, and can still identify a person to someone who knows their habits.
<!-- notice:end -->

It names the salt's id and each option that changes what a reader sees, and says that the times were moved and never by how many weeks.

**What differs from an export.**

- `--project`, `--since`, `--until` and `--as-of` are written in the stored subject's terms: a real project name and real times. The report looks the project up by its pseudonym and moves the window and the as-of time by the shift. A project that no heartbeat has is listed as unmatched by its pseudonym, and never by what you typed.
- `--json` prints the same model a raw report has, pseudonyms in it, and no field that says it was redacted: the notice is a property of the two files.
- The hours of the day grid are read in `--tz` after the shift, so a shift that crosses a daylight saving change moves the local hour by one, as for an export (the credit does not change).
- The command prints, after the files, how many strings its own scan checked.

**A false hit that was a number (found in run 029, backlog T072a; settled by T097).** The scan used to look for each `source_row_id`, and an id of four digits or more is inside a number of a flag's detail: "12066 of 12066 credited seconds (100.0 percent) are from ai coding heartbeats" holds the id `1206`. The generated `autonomous` profile did it, and so would a real export whose ids are small and whose sessions are all ai coding. The row id is no longer a needle and no number is ("What it does not look for" above). The other half of T072a, a flag detail that holds a real stored word of four letters or more, can still stop a report.

**A folder of reports.** `heartline report --all --redact --out DIR` does this for every subject with one salt and writes an index that links them: the file names and the index's names are the pseudonyms, the index is built from the same exports read back, and it has no labels. One hit stops the whole folder and the error names the subject by its pseudonym ([cohort.md](cohort.md), "A folder of reports").

**What a redacted report still says.** The credit of each engine, every gap, the sessions and their lengths, the days with work and the day by hour grid: when the person works, to the hour, in the zone you chose. A shift moves the dates and not the hours. See "What stays identifying" below, which applies to a report as it does to an export.

## What stays identifying

Kept as stored, because the features and the engines need them, and each of them narrows down who you are:

- **When you work.** `time` and `created_at` unless shifted, and in any case the hour of the day, the days of the week and how long a session lasts. A shift does not change them.
- **How you work.** The spacing of heartbeats, the share of writes, how often you switch files, the depth of your folders and the mix of file types.
- **What you run.** `editor`, `operating_system`, the editor and plugin versions in `user_agent`, `ai_model`, `ai_subscription_plan`, `language` and the wakatime-cli version.
- **Sizes.** `lines`, `lineno`, `cursorpos`, line changes, token counts and prompt lengths.

A person who knows you and has an export can often tell it is you. Do not treat a pseudonymised file as public.
