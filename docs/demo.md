# The static demo

A site with no server behind it: the dashboard, a sample report and this documentation, over
**synthetic data** that nothing real went into. It opens from disk (`file://`) or from any static
host, GitHub Pages included. Every page of it says the data is synthetic.

This page says how it is made. Build it with `uv run heartline demo build` and open
`build/demo/index.html`.

## What is in the folder

```text
build/demo/
  index.html          the home page: the banner, and a link to each of the three below
  report.html         the sample report (relative link back to index.html)
  dashboard/          index.html, one script in assets/, and demo-data.js, the snapshot
  docs/               the Sphinx site of docs/ (the documentation, strictly built)
  .nojekyll           so a host that runs Jekyll leaves the folders that start with `_` alone
  .heartline-demo     the marker that says this folder is a demo build
```

Every link is relative, so the folder opens from disk and from any sub-path. **`heartline demo build
[--out DIR]` refuses a folder that is not new, empty or an earlier build** (the marker), because the
dashboard's build clears its own folder first. It runs from a checkout (it needs `docs/`, `web/`,
`npm` and the default `uv sync` groups) and takes about three minutes; `heartline demo snapshot --out
DIR` writes only `demo-data.js`. Nothing is published or uploaded.

## Publishing it

`.github/workflows/pages.yml` builds the folder on a push to `main` and deploys it with GitHub's
Pages actions. It has never run, because there is no repository yet; the settings to change and the
things to check first are in [releasing.md](releasing.md#the-demo-site). **Read the documentation
pages before you publish**: the site's docs are the repository's `docs/` as it stands, internal logs
included.

## The data

`heartline.demo.database` makes the database the demo is built from:

- **Twelve subjects**, `human-1` to `human-4`, `autonomous-1` to `autonomous-4` and `prompted-1` to
  `prompted-4`, three days each, written by [`heartline synth`](synthetic.md) and stored by the real
  importer. They are what the cohort page lists.
- **`run-observed`**, a thirteenth synthetic subject (the `autonomous` profile, seed 5), and three
  invented saved runs in its days, so that the runs view has rows.
- **`run-predicted`**, which stands in for what `heartline transcripts predict` would make of
  `run-observed`: nine in ten of its heartbeats a few seconds off, and six that were not there. It is
  invented here and is not a prediction from any transcript; the demo has no transcript.

Every import is `source_format = synthetic`, and a test checks that every subject name and every
file entity says so. Nothing is read from a real file.

## The snapshot

A page opened from `file://` cannot `fetch` a file, so the dashboard's answers are one script,
`demo-data.js`, that sets `window.HEARTLINE_DEMO` before the dashboard starts:

```text
window.HEARTLINE_DEMO={"_meta":{...},"/api/health":{...},"/api/subjects":{...}, ...};
```

`heartline.demo.snapshot` asks the API (the real app over the demo database, called in process with
FastAPI's `TestClient`, no server) every question the dashboard can ask and keeps the answers. A key
is the path, then `?` and the query's `name=value` pairs in code point order, one pair for each item
of a list, nothing left encoded (`/api/durations?engine=hackatime&group_by=project&subject=human-1&tz=UTC`).
A whole number has no `.0`. The dashboard builds the same key.

What the snapshot holds, for each subject: its summary, its credit per day, its credit by each of
five columns under each of three engines, its sessions, its whole window of heartbeats (as points
when there are at most 5,000, as buckets otherwise), and the flags and features of every session.
Then the cohort table in each of its orders, its outliers and flag evidence, and the runs view at
each of its three tolerances for `run-observed` against `run-predicted`.

`_meta` says `"synthetic": true`, what made the data, the time zone (the demo's days are UTC days
whatever the viewer's zone is) and the number of requests. The snapshot is about 6 MB for the twelve
subjects, and a request the dashboard makes that is not in it is answered with a sentence that says so.

## The dashboard

`npm run build:demo` builds the dashboard to read the snapshot in place of `/api`, as one classic
script that opens from `file://`; every view has the banner "Demo data, synthetic: this is not a
real person's time". How, and the one thing that differs from a server (a zoomed window of a subject
with more than 5,000 heartbeats stays in buckets), is in [web.md](web.md#the-demo-build-t099).

## The sample report

`heartline.demo.report` writes `report.html`: the reviewer's report ([guide](guide/report.md)) of
`autonomous-1`, the synthetic subject with a flag that has evidence (`ai_coding_only_time`). It is
the report `heartline report` writes, with two additions: a notice in front, "Demo data, synthetic",
and a link back to `index.html`, the demo's home page, which sits beside it. The report itself keeps
what every report has, no script and no fetch, and `tests/demo/test_report.py` holds that, that the
link is the only one that leaves the page, and that it says in its first lines that it is synthetic.

## Testing the snapshot

`tests/demo/test_snapshot.py` holds it: every path the front end gets has an answer, the constants
(the point limit, the evidence limit, the five columns, the three tolerances) are the front end's,
and every view of every subject has its requests.

## Testing the site

`tests/demo/test_site.py` has fast checks (what the build refuses, the home page's three links) and
`slow` ones that build the whole site into a temporary folder (`uv run pytest tests/demo/test_site.py
-m slow -n0`, about five minutes; the release checklist runs them): every part is there, every link
and script goes to a file of the folder, no page has a root-absolute link or a link to where it was
built, and the dashboard is one classic script that loads the snapshot first.

The browser tests (`web/e2e/demo.spec.ts`, `site.spec.ts` and `a11y.static.spec.ts`, the Playwright
project `static`) open the built folder from `file://` with **no server behind it**. The last is the
accessibility pass over the demo's dashboard (axe in both themes, the keyboard, the names; docs/web.md
"Accessibility"). The others: the home page and its three links, the
documentation's home page and another page, the sample report's headline and its link back, and each
view of the dashboard (overview, runs, cohort) with data and the banner. Each test records every
request the page makes and fails when one is not to a file, and fails on any script error or
console error, which is what a request the snapshot lacks is. A test deletes no key and breaks
nothing of the real build: it copies the built site, renames one key of the copy's snapshot, and
checks that the browser test then fails.

## What the demo cannot do

- **Nothing it shows is real.** The subjects, their projects and files, the runs and the "predicted"
  subject are generated or invented, and every page says so.
- **It answers a fixed set of questions** made in advance (the snapshot's keys, plus a zoomed window
  cut from the whole one). Another pair of subjects in the runs view, a time window that is not a
  zoom, or any parameter the dashboard does not offer has no answer; the page says so in a sentence.
  Run `heartline serve` on a database of your own for everything.
- **Zooming a subject with more than 5,000 heartbeats stays in buckets** (the autonomous subjects have
  about 16,000 over three days), where a server would draw each heartbeat and the gaps once the
  window holds 5,000 or fewer. The prompted and human subjects zoom as the real dashboard does.
- **The days are UTC days** whatever zone the viewer is in.
- **The documentation is the repository's as it is**, internal logs included (see Publishing it).
