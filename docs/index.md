# heartline

A forensics toolkit for WakaTime-compatible heartbeat data: Hackatime, WakaTime, Wakapi and
wakatime-cli. It reproduces each server's duration rules, rebuilds sessions, raises flags that come
with their innocent explanations, extracts per-session features for a model, and redacts data before
it is shared. It works on exports and local files and never calls a server with anyone's API key.

This is the home page of the documentation site. **New here? Start with the
[user guide](guide/index.md).** The [documentation index](README.md) lists every page in reading order,
and this page's contents are the same pages grouped by what you want to do.

```{toctree}
:caption: User guide
:maxdepth: 1

guide/index
guide/install
guide/import
guide/durations
guide/sessions
guide/flags
guide/features
guide/privacy
guide/report
guide/dashboard
guide/cohort
reviewing
```

```{toctree}
:caption: Reference
:maxdepth: 1

cli
schemas
formats
durations
sessions
breakdown
gaps
features
flags
cohort
model-card
detector-runbook
privacy
robustness
synthetic
transcripts
web
demo
```

```{toctree}
:caption: Design
:maxdepth: 1

project
architecture
decisions
claude-parser-rules
hackatime-tracking
```

```{toctree}
:caption: Project
:maxdepth: 1

README
releasing
changelog
phase2
phase3
transcript-check
export-check
signals
backlog
worklog
scheduling
```
