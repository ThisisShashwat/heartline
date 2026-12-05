# User guide

heartline reads heartbeat data from Hackatime, WakaTime, Wakapi and wakatime-cli, and answers three
questions about it:

- **How many hours is this, and why do two tools disagree?** It reproduces each server's duration
  rule and explains the difference heartbeat by heartbeat.
- **What did the time look like?** Sessions, gaps, daily totals and breakdowns by project and language.
- **Is there anything worth a second look?** Explainable flags, each with the ordinary reasons that
  would produce the same pattern, and how much of the time looks driven by an AI coding agent. A flag
  is a pattern and not a verdict, and heartline never accuses anyone of anything.

The reader can be a team lead looking over a team's hours, a freelancer's client, or you looking at
your own. heartline also turns sessions into features for a classifier, and redacts data before it
leaves your machine. It never calls Hackatime or WakaTime: it works on exports and files you already
have.

## A five minute tour

You need no real data. These commands make a fortnight of made-up heartbeats, import them and look at
them (each is explained on its page, and the next pages build on this database):

```text
$ heartline synth --out demo.json --days 14
$ heartline import demo.json --subject demo
$ heartline durations compare hackatime wakatime --subject demo
$ heartline sessions --subject demo --limit 3
$ heartline gaps --subject demo --top 3
```

The tables are wide: the output on these pages was captured at 130 columns. heartline never cuts a
value to fit the window: a table that would not fit is printed as a block for each row, each line
a column's name and the whole value (`sessions` and `inspect head` do so at 130 columns), and a long
text wraps at its spaces. A window of about 160 columns shows them as tables; or add `--json` to any
command that prints a report to get the whole thing as JSON.

Every command in this guide is run by a test against generated data, and where a page shows output,
the test checks that it is what the command prints. The one exception is the pages' `bash` blocks
(building, installing and fetching a listing with `curl`), which are run by hand<!-- internal:start -->: [releasing.md](../releasing.md)
says which and when<!-- internal:end -->.

## The pages

1. [Install](install.md): from a checkout, the dashboard build, a wheel.
2. [Import data](import.md): generated data, then every format heartline reads.
3. [What the engines credit](durations.md): the three duration rules, why they disagree, days and streaks, checking against a server.
4. [Sessions, breakdowns and gaps](sessions.md): the shape of the time.
5. [Flags](flags.md): patterns worth a second look, with the innocent explanations beside them.
6. [Features for a classifier](features.md): per-session features and labels, as Parquet.
7. [Sharing data safely](privacy.md): redacted exports and the leak scan.
8. [The reviewer's report](report.md): one page to read about one person, as HTML and Markdown, redacted when it has to be sent.
9. [The dashboard and the API](dashboard.md): `heartline serve`.
10. [Many subjects at once](cohort.md): one row for each subject, who stands out, and a folder of reports with an index to start from.

<!-- internal:start -->
If you read someone else's hours, or hold an export for the first time, [reviewing.md](../reviewing.md)
is the page for you.
<!-- internal:end -->
Beyond the guide, [the command reference](../cli.md) says how the options behave<!-- internal:start -->, and
[the documentation index](../README.md) lists everything, including how heartline is built and why<!-- internal:end -->.
