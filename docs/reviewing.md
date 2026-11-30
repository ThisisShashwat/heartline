# Reviewing with heartline

This page is for the person who has to decide whether to believe a set of hours, and for the person who
holds a real export for the first time. The first half says which question the report answers where.
The second half is the order to work in the first time real data comes in, and what to write down when
it surprises you, because every part of heartline was built and tested on generated data and a real
export is where that will stop being enough.

heartline surfaces evidence. It does not decide anything, and a flag is never a verdict.

## The reviewer's questions

[The report](guide/report.md) is one page to read about one person. These are the questions a reviewer
asks and the part that answers each:

| Question | Where the report answers it |
|---|---|
| How many hours is this? | **Hours**: what each engine credits. Hackatime's is ported from Hackatime's own code and checked against its SQL. |
| Why does another tool say a different number? | **Hours**, under each pair of engines: the table of what each did with each kind of gap, and the sentence under it. |
| Did the person work on most days, or in one burst? | **Days**: days of 15 minutes or more, and the streak as of the data's last day. |
| Which projects got the time? | **Projects**, under both attributions, which differ when a gap lies between two projects. |
| Is it a few long sittings or many short ones? | **Sessions**: the count, the median and the ninth decile of their length, the longest few. |
| Are the pauses arranged? | **Gaps** and the flags `metronomic_cadence` and `gaps_just_above_cap`. |
| Is there anything that deserves a closer look? | **Flags**: each with its evidence and the ordinary reasons that would explain the same pattern. |
| At what hours of the day? | **Rhythm**, in the zone named at the top. |
| What must I not conclude? | **What this report cannot tell you**, the same in every report. |

Three things to keep in view. A **difference between engines is a difference between rules**, not a
sign that someone gamed one of them. A **flag with evidence is a reason to look, with the innocent
explanation written beside it**; a flag with none says that the rule found nothing, which is not the
same as clean. And **the thresholds of every flag are judgement**: nothing was measured against labelled
data, because none exists.

The report is made to be read in two minutes, and that is a design target and not a measurement: what
is tested is a proxy (the summary is at most 120 words, every section opens with a plain sentence, and
the headline numbers come before the first heading of detail). No reviewer has read one yet.

## One project at a time

The question is often about one project in an account that has many. `heartline subjects copy --project NAME --from me --to me-NAME` makes a subject of that project's heartbeats (the source keeps all of its rows, and running it again adds nothing), and then every command and the report take `--subject me-NAME`. The copy's Hackatime credit is the project's row under `breakdown --by project --attribution group`, not the `owner` row; [the command reference](cli.md) says why, and that `cohort` would count the copy beside the account it came from.

## Your first real export

Everything here has run on generated data only. When you hold a real export, the order that
finds problems earliest is the one below. Keep the export outside the repository, and never commit it.

```text
$ heartline import export.json --subject first --db first.duckdb
$ heartline inspect rejects --db first.duckdb
$ heartline report --subject first --db first.duckdb --out first-report.md
$ heartline verify export.json
```

1. **Import it** (`export.json` stands for your file: the guide runs these lines on a small synthetic
   export). Read the summary. If every row is rejected, the format is not what the reader expects:
   the error names the field.
2. **Read the rejects.** `inspect rejects` lists the rows that were refused with the reason for each (the
   guide's small export has five). A reason that quotes a value is as identifying as the file, so do not
   paste it anywhere.
3. **Make the report** and read the first screen, then the **Source** section: do the formats and the
   counts match what you were told the file holds?
4. **Verify it.** `heartline verify` compares the engine's total with the one the file carries
   (`export_info.total_duration_seconds` for an export, `total_seconds` for a listing). It exits 1 when
   the difference is beyond the bound it states, and the output says by how much and why it may be:
   on the guide's small export it does exit 1, because the five rows of step 2 are missing from
   heartline's total, and it says so. Explain every reject first. A total that still does not verify
   after that is a finding for `architecture.md` section 11.

### What to write down for every surprise

A surprise is anything a doc says is unverified and the file shows, or anything the file shows that no doc
mentions. Write each down in the place the next reader will look:

- **`formats.md`**, in the section of that format: what the real file does, replacing the `?` or the line
  that says unverified. Say what you looked at and how you know.
- **`architecture.md` section 11**: set the row's status to `settled` with the date and where the
  evidence is, or add a row, as `open` with what would settle it.
- **A synthetic fixture that reproduces it**, so that the surprise is tested for ever after without the
  real file: the smallest file in the format that shows the same thing, made by hand or by
  `heartline synth`, in `tests/fixtures/<format>/` with a README that says it is synthetic and what each
  row is for, then a test that fails without the fix. **Never copy real rows into the repository**, not
  even with the names changed.

### Measuring the transcript predictor (T034b)

If the export covers the window of this repository's agent runs (`runs.jsonl`), these four steps
settle the open items about `ai_session` and about the predictor's precision and recall. They need the
real export, so they are not run here (`transcripts predict` reads every transcript under the folder it
is given, and `runs validate` looks only inside each run's window):

```bash
heartline import run-window.json --subject observed --db real.duckdb
heartline transcripts predict ~/.claude/projects --subject predicted --db real.duckdb
heartline runs load runs.jsonl --db real.duckdb
heartline runs validate --observed observed --predicted predicted --db real.duckdb
```

Run the last one again with `--tolerance 10` and `--tolerance 30` (the default is 60 seconds), and write
what it shows in `architecture.md` section 10 and `docs/transcripts.md`: whether the session key holds,
the share of heartbeats with no run's session, and precision and recall at 10, 30 and 60 seconds. Settle
the `ai_session` row of section 11 either way.

Next: [the command reference](cli.md), and [the documentation index](README.md) for how heartline is
built.
