# Many subjects at once

Everything so far looked at one person's heartbeats. When you hold many people's heartbeats at once (a team,
a class, a set of projects), or a set of labelled profiles, the questions change: which of them should I read first, and how do
they differ? Three commands answer from the same database, and a fourth writes a folder of reports you
can read in a browser. None of them ranks anyone: a subject that stands out or has evidence of a flag
is a place a reviewer may look, and nothing more.

## Make a small cohort

This page uses a database of its own, `cohort.duckdb`, so that the commands read three subjects and not
the ones the earlier pages made. The first is `demo` again (from [the import page](import.md)), and the
others are one more of each of the other two profiles of the generator that look like a person at a
keyboard, `human` and `prompted` (see [the synthetic data](../synthetic.md)):

```text
$ heartline synth --out human.json --profile human --days 14 --seed 2
$ heartline synth --out prompted.json --profile prompted --days 14 --seed 3
$ heartline import demo.json --subject demo --db cohort.duckdb
$ heartline import human.json --subject human-2 --db cohort.duckdb
$ heartline import prompted.json --subject prompted-3 --db cohort.duckdb
```

## One row for each subject

```text
$ heartline cohort table --db cohort.duckdb
3 subjects, a session ends after 900 s without a heartbeat, days in UTC
┌────────────┬────────────────┬────────────┬─────────────┬──────────┬─────────────┬────────────┬──────────┐
│ subject    │ label          │ heartbeats │ active days │ sessions │ hackatime s │ wakatime s │ wakapi s │
├────────────┼────────────────┼────────────┼─────────────┼──────────┼─────────────┼────────────┼──────────┤
│ demo       │ human          │ 1883       │ 10          │ 31       │ 180397.0    │ 223575.0   │ 214164.0 │
│ human-2    │ human          │ 2351       │ 12          │ 42       │ 224823.0    │ 280072.0   │ 269695.0 │
│ prompted-3 │ human-prompted │ 6083       │ 9           │ 21       │ 132077.0    │ 191734.0   │ 179227.0 │
└────────────┴────────────────┴────────────┴─────────────┴──────────┴─────────────┴────────────┴──────────┘
active days: days with a heartbeat. hackatime s, wakatime s and wakapi s: what the engine credits
for all of the subject's heartbeats, the gaps between sessions included.
120 columns in all: --json or --out FILE has them.
```

`cohort table` prints a row for every subject with heartbeats: how many, on how many days, in how many
sessions, and what each engine credits. The label comes from the header of a generated file, or from a
CSV you give with `--labels`. Add `--json`, or `--out FILE`, for the whole table: 120 columns, with the
median and the 90th percentile of every feature over the subject's sessions and, for each flag, the
sessions it found evidence in. Each subject costs a second or more, so a database of 200 subjects takes
minutes. [The cohort table](../cohort.md) says what every column is.

Who stands out in a column, and where each flag found evidence:

```text
$ heartline cohort outliers --column sessions --db cohort.duckdb
3 subjects, outliers beyond a robust z of 3.5
An outlier is unusual compared with this cohort and says nothing about why.
Fewer than 8 subjects say nothing about what is usual, so no outlier is reported. How each column is
spread:
┌──────────┬──────────┬────────┬─────┬──────┬─────┐
│ column   │ subjects │ median │ p10 │ p90  │ mad │
├──────────┼──────────┼────────┼─────┼──────┼─────┤
│ sessions │ 3        │ 31     │ 23  │ 39.8 │ 10  │
└──────────┴──────────┴────────┴─────┴──────┴─────┘
```

```text
$ heartline cohort flags --sort late_arrival --db cohort.duckdb
3 subjects, 14 flags checked, the most sessions with evidence of late_arrival first
Flags are evidence for a human reviewer, not verdicts.
3 subjects have no evidence of these flags.
evidence: the pieces of evidence. sessions: the sessions that hold some. credited s: what Hackatime
credits inside those sessions.
```

An outlier is unusual compared with this cohort and says nothing about why, and fewer than 8 subjects
say nothing about what is usual, so with three the first command shows the spread of the column and
reports no outlier. `cohort flags` lists, for each subject and flag with evidence, the flag's role, the
pieces of evidence and the sessions that hold one, with what else could explain them. The notes come
in the two groups the report has: "Signs that nobody was attending" (role `evidence`) and "What
produced these heartbeats" (role `context`, which tool sent the rows, something a person using the same
tool shows too), each flag with the unit it counts in. These three people trip nothing.
`--sort` takes one flag id or one column, never two: no number here combines two flags.

## A folder of reports

```text
$ heartline report --all --out triage --db cohort.duckdb
wrote 3 reports and the index to triage
```

That writes the report of every subject (`report-demo.html` and `report-demo.md`, and so on) and, with
them, `index.html` and `index.md`: the cohort table with a link on each name, and each flag with the
ordinary reasons that would produce the same evidence. Open `index.html` in a browser. Like a report it
is one file with its own style, no script and nothing fetched, and its names are text whatever they
contain: a subject called `<script>` shows as that, and its file is named from its letters and digits.

`--sort` puts one question first. This puts the subjects with the most sessions at the top (a flag id
there would put first the subjects with the most sessions of that flag's evidence, which is where a
reviewer short of time would start):

```text
$ heartline report --all --out triage --sort sessions --overwrite --db cohort.duckdb
wrote 3 reports and the index to triage
```

The folder is made when it does not exist (its parent has to). Every file is checked before any is
written, an existing one needs `--overwrite`, and an error writes nothing. `--tz`, `--scope`, `--since`,
`--until`, `--threshold`, `--config`, `--project`, `--limit` and `--format` mean what they mean for one
report, and apply to every subject.

## Sending the folder

Without `--redact` the folder is raw: it names every subject's projects, files and machines, and each
page opens with a notice that says not to forward it. To send it, with the salt that
[`heartline privacy init`](privacy.md) made beside the database:

```text
$ heartline report --all --redact --shift-weeks 52 --out shared --db cohort.duckdb
wrote 3 reports and the index to shared
leak scan: clean, 22 strings against 217 stored names, this computer's user and host names and 9 patterns
```

The last line counts the strings checked and the stored names looked for, summed over the subjects. It
does not count this computer's user name and host name, which every scan looks for as well: how many
there are depends on the machine, and the line is the same for the same data wherever it runs.

That one salt makes every pseudonym, so a subject has the same name in the index, in its own report and
in an export made with that salt, and a project two subjects share is one pseudonym in both reports.
Each subject's report is built from its redacted export, read back, and the index from the same
read-back data, never from the stored table with its names replaced: that table would show the times
`--shift-weeks` moves. A redacted index has no labels, since a label is something you wrote about a
stored subject and the export does not carry it. `--subject-label` is refused with `--all`, because it
would give every subject the same name.

Every report is scanned for stored names, and one hit stops the whole folder: nothing is written, and the
error says which subject by its pseudonym (`the report of subject-1f3a...`), never by its name. The scan
can stop a report that holds no name: [privacy.md](../privacy.md) says when.

[The cohort table](../cohort.md) has every column, the outlier rule and the reasons for the choices
above. Next: [the command reference](../cli.md).
