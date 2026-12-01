# heartline

An open-source toolkit for understanding and auditing WakaTime-compatible coding time (Hackatime,
WakaTime, Wakapi): reproduce how each server credits time, rebuild sessions, explain gaps, compare
people or projects, and see how much of the time was driven by an AI coding agent. It raises flags
that come with their innocent explanations, extracts per-session features for a classifier, and
redacts data before it is shared. It works on exports and local files and never calls a server with
anyone's API key.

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
claude-parser-rules
```

```{toctree}
:caption: Project
:maxdepth: 1

README
releasing
changelog
```
