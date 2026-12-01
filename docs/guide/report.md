# The reviewer's report

`heartline report` turns one subject's heartbeats into a report you can read in a couple of minutes: how
many hours it is under each server's rule, why the rules disagree, which days and projects the time
fell on, what the sessions and gaps looked like, and every flag with the ordinary reasons that would
produce the same pattern. It writes two files with the same content, a Markdown file and one HTML page
(no script, nothing fetched, light and dark and print styles), so you can read it in a terminal, in a
browser or on paper. On paper, and where a browser forces its own colours, the time an engine loses is
drawn as an outline beside the solid credited time, so the two bars still differ in grey.

It is evidence for a person to read. It never accuses anyone of anything, and its last section lists what
it cannot tell you.

## Make one

```text
$ heartline report --subject demo --out report.md
```

That wrote `report.md` and `report.html` side by side (`--format md` or `--format html` writes one of
them, and `--out` can name an existing folder, which gets `report.md` and `report.html`). A file that
exists is never replaced without `--overwrite`, and an error writes nothing at all. `--tz Asia/Kolkata`
sets the zone the days and hours are read in, and `--since` and `--until` narrow the window.

## The first screen

Everything you need for a first impression is above the first heading:

```markdown
# Report for demo

> **Raw report.** It names the projects, files and machines of the person it is about. Do not forward it. `heartline report --redact` writes one that does not.

> **Generated data.** Nothing in this report is a person's time.

1,883 heartbeats, 2024-01-01 to 2024-01-12 (UTC). The engines credit hackatime 50h 06m 37s, wakatime 62h 06m 15s, wakapi 59h 29m 24s. Days of 15 minutes or more: 10 of 10, streak 6. 31 sessions. No flag has evidence, which shows nothing either way.
```

The notice says what kind of report this is (raw, redacted, or about generated data), and the summary is
at most 120 words: how many heartbeats over which days, what each engine credits, how many days reached
15 minutes and the streak, how many sessions, and which flags have evidence. The last sentence says so when
no flag has evidence, when only the flags about the tool that sent the heartbeats do (a person using the
same tool shows the same), and otherwise how many flags of each of the two groups do, never a verdict. Each
section below then opens with one plain sentence that says what it shows, so you can stop after the
sentences.

## What each part says

| Section | The question it answers |
|---|---|
| Source | Where did these heartbeats come from, and how many rows were refused? |
| Window | Over which times, and in which scope? |
| Hours | How many hours is this under each rule, and why do the rules disagree? |
| Days | On how many days did the person work 15 minutes or more, and what is the streak? |
| Projects | Where did the time go, by project, language and category? |
| Sessions | Was it a few long sittings or many short ones? |
| Gaps | How long were the pauses, and what does each engine do with the long ones? |
| Flags | Is there anything a reviewer might want to look at, what else would explain it, and where would I look next? The flags come in two groups: signs that nobody was attending, and what produced these heartbeats (which tool sent them). |
| Rhythm | At which hours of the day did the time fall? |
| What this report cannot tell you | What must I keep in mind while reading all of this? |

## Reading the differences between engines

The engines credit the same heartbeats by their own rule: Hackatime credits a gap up to 120 seconds
and the timeout for a longer one, WakaTime credits the whole gap up to 15 minutes and nothing for a
longer one, and Wakapi credits up to 10 minutes. Under **Hours**, each pair of engines has a table with a
row for every way the two treated a heartbeat's gap:

- **outcome a** and **outcome b** are what each engine did: `joined` (credited the whole gap), `capped`
  (credited the timeout instead of a longer gap), `dropped` (credited nothing for a long gap) or `first`
  (started a chain).
- **difference s** is the second engine's credit minus the first's, so a positive number means the
  second engine credits more.
- **what happened** says it in words.

Read a difference as a difference between rules and not as an error in either: for a pause of five
minutes between two bursts of work, WakaTime credits all 300 seconds and Hackatime credits 120, and
nobody did anything wrong. The WakaTime engine follows the documented rule and has not
been checked against the service (its row says `documented`), and none of the three was checked against
a real server's totals.

## Naming projects first

A reviewer who was asked about one project can put it at the top of the project tables:

```text
$ heartline report --subject demo --out project.md --project synthetic-tools
```

A name that no heartbeat has is said so in the summary and under the project tables ("No heartbeat
has: ..."), so a typo shows.

## Sending it to someone

A report without `--redact` names projects, files and machines, and its first lines say not to forward
it. For a report that can be sent, `--redact` builds it from the subject's redacted export, read back,
and checks its text for the names that were stored before it writes anything:

```text
$ heartline report --redact --subject demo --subject-label person-7 --shift-weeks 52 --out shared.md
```

It needs the salt that [`heartline privacy init`](privacy.md) made, and takes the options of
`privacy export` (`--subject-label`, `--keep-branch`, `--shift-weeks`, `--whole-seconds`). The two files
open with a notice that names the salt's id and the options (never the salt, and never how many weeks
the times were moved by). Someone who is given only the export and imports it makes the same report,
which is what makes it safe to send. "Pseudonymised" still means that the hours and the rhythm of the day
can identify a person to someone who knows their habits: [privacy.md](../privacy.md) has the details,
including the one case where the check refuses a report that holds no name.

<!-- internal:start -->
For what to do the first time you hold a real export, see [reviewing.md](../reviewing.md).
<!-- internal:end -->

To write the report of every subject in a database, with an index to start from, see
[many subjects at once](cohort.md). Next: [the dashboard and the API](dashboard.md).
