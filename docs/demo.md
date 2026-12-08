# The static demo

A site with no server behind it: the dashboard, a sample report and this documentation, over
**synthetic data** that nothing real went into. It opens from disk (`file://`) or from any static
host, GitHub Pages included. The home page says its subjects are invented and the sample report
says its data is generated; no page has a notice above it.

This page says how it is made. Build it with `uv run heartline demo build` and open
`build/demo/index.html`.

## What is in the folder

```text
build/demo/
  index.html          the home page: what heartline is, a two-minute tour that links each
                      of the three below (and five pages of the guide), and a quickstart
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
things to check first are in [releasing.md](releasing.md#the-demo-site). **Publish the public build,
not the full one**: the full build's `docs/` is the repository's `docs/` as it stands, working notes
included. A public site is built with `--public`, below.

## The public build

`uv run heartline demo build --public --out DIR` builds the same folder with one difference, the
documentation, and one more step, a search of everything it built for text that must not be public.

**The pages.** `heartline.demo.public.PAGES` is the whole list: the guide's `index`, `install`,
`import`, `durations`, `sessions`, `flags`, `privacy`, `report`, `dashboard` and `cohort`, and the
references `cli`, `formats`, `schemas` and `model-card`. Where the guide and the reference have a page
of the same name (`durations`, `sessions`, `flags`, `privacy`, `cohort`) the public site has the
guide's, because the reference pages go into more detail than a first visit needs. The pages are copied into a folder of their own with a home page and a configuration that name only them (so the sidebar and the home page
link only to pages that exist), and Sphinx builds it strictly: a warning fails it. Two things are done
to a copy and never to the source:

- **A link to a page that is not in the list becomes its words**, and a list entry that is only such
  a link is dropped (the guide's list of pages has no "Features" entry here).
- **A stretch fenced between an `internal:start` and an `internal:end` HTML comment is cut out.** A fence
  alone on its lines takes its lines with it, and one inside a line takes only its text. The fences
  are in the pages that quote figures of a particular account (`formats.md`, `model-card.md`) and the
  sentences that point at the project's working notes (`guide/index.md`, `guide/install.md`,
  `guide/report.md`). An HTML comment is invisible in the full site and on GitHub. A fence that is
  opened and not closed is an error.

**The markers.** The build searches every file of the folder (the dashboard, the snapshot, the
sample report and the documentation; a binary file is left out) for a list of personal and internal
markers that is kept with the project's private working notes, whatever the case: names, home
folders and paths of a machine, the repository's own run logs and plans, and figures of a real
account. A copy of the repository without that list has nothing to search for and the build says
nothing about it. A hit raises an error that names the file and the kind of marker and **never the
text**, and the folder is left as it is, so it is not to be published. The search does not replace
reading the pages: it finds a marker, not a sentence that gives something away without one. A public
build goes into a new folder or an earlier public build, because Sphinx never removes a page and a
public build into a full build's folder would keep the internal pages beside the public ones.

`tests/demo/test_markers.py` holds the scanning code (what is found in any case, what is left out, how
a hit is reported); `tests/demo/test_public.py` holds the pages, the cutting, the links, and **builds
the public documentation and searches the output**. The whole public build, dashboard included, is a
`slow` test with the other builds of the folder. Nothing is published by the build.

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

**What the flags show on it (T119).** The flags of phase 3 fire on the `autonomous` subjects and on
nothing else: `sparse_prompts`, `unbroken_agent_session` and `round_the_clock_days` (signs that nobody
was attending), and `agent_tool_only` and `ai_coding_only_time` (what produced the heartbeats, which a
person using the same tool shows too). None fires on `human-*`, on `prompted-*` (whose hand edits carry
an editor field) or on `run-predicted`. `continuous_coverage` fires on no subject: it stays at 24
hours (T106) and no synthetic session is that long, so the flag that shows a long session with no editor
in it is `unbroken_agent_session`. This is by construction (docs/synthetic.md: an agent's rows are stored
late and carry no editor field, a person's are not), and `tests/demo/test_flags.py` holds it: it shows
the dashboard and the report grouping and nothing about how real work looks.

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
script that opens from `file://`; every view has a link back to the demo's home page. How, and the one thing that differs from a server (a zoomed window of a subject
with more than 5,000 heartbeats stays in buckets), is in [web.md](web.md#the-demo-build-t099).

## The sample report

`heartline.demo.report` writes `report.html`: the reviewer's report ([guide](guide/report.md)) of
`autonomous-1`, the synthetic subject whose flags have evidence (`ai_coding_only_time`,
`sparse_prompts`, `agent_tool_only` and, over the demo's three days, `unbroken_agent_session` and
`round_the_clock_days`), in the report's two groups: "Signs that nobody was attending" and "What produced
these heartbeats". It is the report `heartline report` writes (which says that its data is generated, as it does for
any input from `heartline synth`), with one addition: a link back to `index.html`, the demo's home
page, which sits beside it. The report itself keeps
what every report has, no script and no fetch, and `tests/demo/test_report.py` holds that, that the
link is the only one that leaves the page, and that the demo adds no notice in front.

## Testing the snapshot

`tests/demo/test_snapshot.py` holds it: every path the front end gets has an answer, the constants
(the point limit, the evidence limit, the five columns, the three tolerances) are the front end's,
and every view of every subject has its requests.

## Testing the site

`tests/demo/test_site.py` has fast checks (what the build refuses, the home page's links) and
`slow` ones that build the whole site into a temporary folder (`uv run pytest tests/demo/test_site.py
-m slow -n0`, about five minutes; the release checklist runs them): every part is there, every link
and script goes to a file of the folder, no page has a root-absolute link or a link to where it was
built, and the dashboard is one classic script that loads the snapshot first.

**Every link resolves, and the build checks it.** `heartline.demo.links` reads every HTML page of the
folder and holds each `href` and `src` to three rules: it names a file of the folder (a folder means its
`index.html`), a `#fragment` names an element of that page, and nothing a page fetches (a script, a
stylesheet, an image) comes from outside; only an `<a>` may point to another site. `heartline demo
build` runs it last, in both builds, and fails naming the first broken links.
`tests/demo/test_links.py` holds the rules on small folders and `test_site.py` runs them over the whole
public build.

The browser tests (`web/e2e/demo.spec.ts`, `site.spec.ts`, `a11y.static.spec.ts` and
`tour.static.spec.ts`, the Playwright project `static`) open the built folder from `file://` with
**no server behind it**. `a11y.static.spec.ts` is the accessibility pass over the demo's dashboard (axe
in both themes, widths of 1,280 and 390 px, the keyboard, the names; docs/web.md "Accessibility") and
`tour.static.spec.ts` holds the other pages to the same axe rules and to "no sideways scroll": the home
page, the sample report and five pages of the documentation, in both themes at both widths. The others:
the home page and its links, the
documentation's home page and another page, the sample report's headline and its link back, and each
view of the dashboard (overview, runs, cohort) with data and the link back home. Each test records every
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
- **The full build's documentation is the repository's as it is**, internal logs included (see
  Publishing it); a public site is built with `--public`.
