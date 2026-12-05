# heartline

An open-source toolkit for understanding and auditing WakaTime-compatible coding time (Hackatime,
WakaTime, Wakapi): reproduce how each server credits time, rebuild sessions, explain gaps, compare
people or projects, and see how much of the time was driven by an AI coding agent.

**[Try the demo](https://thisisshashwat.github.io/heartline/)**: a dashboard, a sample report and the
documentation over made-up data, in the browser, with nothing to install.

[![The dashboard's timeline: sessions, heartbeats and the gaps inside a session, for a synthetic subject](docs/screenshots/dashboard-timeline.png)](https://thisisshashwat.github.io/heartline/)

## What it does

Two tools can report different hours for the same coding session, because each server decides for
itself how long a pause still counts. heartline imports exports and wakatime-cli queues, reproduces the
duration rules of Hackatime, WakaTime and Wakapi (each labelled with how sure we are of it),
reconstructs sessions, raises explainable flags and extracts per-session features. It writes a report
(one HTML file, no script, with a redacted mode that can be shared), compares many subjects side by
side, and has an experimental classifier for agent-driven sessions that is trained on synthetic data.
It works on files you already have: it never calls Hackatime or WakaTime with anyone's API key. A flag
is a pattern with innocent explanations beside it, never a verdict.

Fourteen flags point at patterns in the heartbeats (sessions that never pause, heartbeats only an
agent's tools send, round-the-clock days) and say which tool sent them; what they show and what they
cannot is in [docs/flags.md](docs/flags.md).

| | |
| --- | --- |
| [![The cohort: one row for every subject, and who stands out](docs/screenshots/dashboard-cohort.png)](docs/guide/cohort.md) | [![A sample report: hours under each engine, and the flags with their evidence](docs/screenshots/sample-report.png)](docs/guide/report.md) |
| The cohort view compares many subjects ([guide](docs/guide/cohort.md)). | The report is one file a reviewer can read ([guide](docs/guide/report.md)). |

## Install

heartline is not on a package index yet: install it from a checkout. It needs Python 3.12 or newer
(CI runs it on 3.12 and 3.14) and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/thisisshashwat/heartline
cd heartline
uv sync
uv run heartline --version
```

The command line needs nothing more. The dashboard (`heartline serve`) is built once with Node and
npm: `npm --prefix web ci` and `npm --prefix web run build`. A wheel that carries the dashboard comes
from `uv build` ([docs/guide/install.md](docs/guide/install.md)).

## A 60-second quickstart

No real data is needed: `synth` writes a made-up Hackatime export of 14 days, marked synthetic inside
the file, and `import` stores it as such.

```bash
uv run heartline synth --out demo.json --days 14
uv run heartline import demo.json --subject demo --db demo.duckdb
uv run heartline durations compare hackatime wakatime --db demo.duckdb
uv run heartline sessions --db demo.duckdb --limit 5
uv run heartline flags --db demo.duckdb
uv run heartline report --db demo.duckdb --out report.html --format html
```

`durations compare` says why the two engines credit different hours, heartbeat by heartbeat;
`report.html` is the page a reviewer reads. Real exports are imported the same way and should not be
committed anywhere ([docs/privacy.md](docs/privacy.md)). With the dashboard built:

```bash
uv run heartline serve --db demo.duckdb
```

To build the demo site of the link above yourself, `uv run heartline demo build --public --out
build/demo` writes it as plain files ([docs/demo.md](docs/demo.md)).

## Where to read more

- [docs/guide/index.md](docs/guide/index.md): the user guide, from install to the dashboard. Every command in it is run by a test.
- [docs/README.md](docs/README.md): every document, in reading order.
- [docs/architecture.md](docs/architecture.md): how it is built and why.
- [docs/privacy.md](docs/privacy.md): what leaves your machine when you export, and how to share safely.
- [CHANGELOG.md](CHANGELOG.md): what changed in each version.

## Status

The command line, the JSON documents ([docs/schemas.md](docs/schemas.md) says what a change may do
to them) and the file formats are the stable part. The flags' default thresholds are judgement and
the classifier is an experimental baseline trained on synthetic data
([docs/model-card.md](docs/model-card.md)); read both as aids to a person who reads the hours, not as
a ruling. Every fixture and the demo are synthetic ([docs/architecture.md](docs/architecture.md)
section 11 lists what real data would still settle). No license has been chosen yet, so none is
granted.

## Development

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm --prefix web test
uv run sphinx-build -W --keep-going -b html docs site
```

The whole suite runs in parallel and takes 15 to 25 minutes (more on a machine with few cores), so
while you work run the part you changed, such as `uv run pytest tests/commands`. The last command
builds the documentation site into `site/` (open `site/index.html`). It fails on any warning, including
a broken link. [docs/releasing.md](docs/releasing.md) is the release checklist.

## Built with Claude Code

heartline was built with [Claude Code](https://claude.com/claude-code); the commits carry its
`Co-Authored-By` trailer.
