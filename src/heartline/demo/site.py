"""The whole static demo in one folder (T101): the documentation, a sample report, the dashboard
with its snapshot and a home page that links them, all plain files with relative links, so the
folder opens from disk and from any static host, GitHub Pages included.

The documentation and the dashboard are built by their own tools (Sphinx, Vite), so this runs from
a checkout of the repository with `npm` and the documentation tools installed (`uv sync`, `npm
--prefix web install`). Nothing is published or uploaded, and nothing is read from a real file.
"""

import shutil
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

from heartline import __version__
from heartline.demo.database import build_database
from heartline.demo.links import check_links
from heartline.demo.public import build_public_docs, check_markers
from heartline.demo.report import FILE as REPORT
from heartline.demo.report import write_sample
from heartline.demo.snapshot import write_snapshot

ROOT = Path(__file__).parents[3]
WEB = ROOT / "web"
DOCS = ROOT / "docs"
MARKER = ".heartline-demo"  # what says a folder is an earlier demo build, safe to build into again
PUBLIC_MARK = ".heartline-public-docs"  # what says a docs folder is an earlier public build
DASHBOARD = "dashboard"
DOCS_DIR = "docs"
HOME = "index.html"
HOME_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>heartline demo</title>
<style>
:root {{ --page: #f9f9f7; --text: #0b0b0b; --text-2: #52514e; --surface: #fcfcfb; --edge: #c3c2b7;
  --accent: #eb6834; --link: #1a5fb4; }}
@media (prefers-color-scheme: dark) {{ :root {{ --page: #0d0d0d; --text: #f0efec; --text-2: #c3c2b7;
  --surface: #1a1a19; --edge: #383835; --accent: #d95926; --link: #6fa8f0; }} }}
body {{ margin: 0; background: var(--page); color: var(--text);
  font: 16px/1.5 system-ui, sans-serif; }}
main {{ max-width: 42rem; margin: 0 auto; padding: 1.5rem 16px 3rem; }}
a {{ color: var(--link); }}
li {{ margin: 0.75rem 0; }}
h2 {{ margin: 2rem 0 0.5rem; font-size: 1.25rem; }}
.lead {{ font-size: 1.1rem; }}
.tour {{ padding-left: 1.25rem; }}
.tour > li {{ margin: 1.25rem 0; padding-left: 0.25rem; }}
.tour strong a {{ font-size: 1.1rem; }}
.tour p {{ margin: 0.25rem 0 0; }}
dt {{ margin-top: 0.75rem; font-weight: 600; }}
dd {{ margin: 0.1rem 0 0; }}
pre {{ margin: 0.5rem 0; padding: 0.75rem; overflow-x: auto; background: var(--surface);
  border: 1px solid var(--edge); border-radius: 4px; font-size: 0.85rem; }}
.muted {{ color: var(--text-2); font-size: 0.9rem; }}
</style>
</head>
<body>
<main>
<h1>heartline demo</h1>
<p class="lead">heartline is an open-source toolkit for understanding and auditing
WakaTime-compatible coding time (Hackatime, WakaTime, Wakapi).</p>
<p>Two tools can report different hours for the same coding session, because each server decides
for itself how long a pause still counts. heartline reproduces those rules, rebuilds sessions from
the raw heartbeats, explains gaps, compares people or projects, shows how much of the time an AI
coding agent drove, and raises flags that come with their innocent explanations: a flag is a
pattern worth a second look and never a verdict. It works on files you already have and never
calls a server. These pages show it on twelve invented subjects.</p>
<h2>A two-minute tour</h2>
<ol class="tour">
<li><strong><a href="{dashboard}/index.html">The dashboard</a></strong>
<p>Choose a subject, then read the credit of each engine, the days, a timeline you can zoom and
the sessions with their flags and features. Try <code>autonomous-1</code> and then
<code>human-1</code> and compare their timelines.</p></li>
<li><strong><a href="{report}">A sample report</a></strong>
<p>What a reviewer reads for one subject: the hours under each engine and why they differ, the
flags with their evidence, and what the report cannot tell you. One file, no script.</p></li>
<li><strong><a href="{docs}/index.html">The documentation</a></strong>
<p>Read {about_docs}. Start with <a href="{docs}/guide/index.html">the user guide</a>, or go to
<a href="{docs}/guide/install.html">install</a>,
<a href="{docs}/guide/durations.html">what the engines credit</a>,
<a href="{docs}/guide/flags.html">flags</a> or
<a href="{docs}/guide/privacy.html">sharing data safely</a>.</p></li>
</ol>
<h2>In the dashboard</h2>
<dl>
<dt>Overview</dt>
<dd>One subject: credit under Hackatime, WakaTime and Wakapi rules, credit per day, a timeline of
sessions and heartbeats, the sessions, and a breakdown by project, language and more.</dd>
<dt>Runs</dt>
<dd>An agent's saved runs set against the heartbeats a transcript predicts for them, and how well
the two agree.</dd>
<dt>Cohort</dt>
<dd>Every subject in one table, who stands out, and the evidence behind each flag.</dd>
</dl>
<h2>Try it on your machine</h2>
<p>From a checkout of the repository:</p>
<pre tabindex="0">uv sync
uv run heartline synth --out demo.json --days 14
uv run heartline import demo.json --subject demo --db demo.duckdb
uv run heartline durations compare hackatime wakatime --db demo.duckdb
uv run heartline sessions --db demo.duckdb --limit 5
uv run heartline flags --db demo.duckdb</pre>
<p class="muted">heartline {version}. Built by <code>heartline demo build</code>
(docs/demo.md in the repository).</p>
</main>
</body>
</html>
"""


def home_page(public: bool = False) -> str:
    """The home page. The public build's documentation is the guide and the reference pages."""
    return HOME_PAGE.format(
        dashboard=DASHBOARD,
        report=escape(REPORT),
        docs=DOCS_DIR,
        about_docs="the user guide and the reference"
        if public
        else "the user guide and the design",
        version=escape(__version__),
    )


def check_out(out: Path) -> None:
    """Raises ValueError unless `out` is new, empty or an earlier demo build (it has the marker).
    A build clears the dashboard's folder, so it never goes into a folder that holds anything
    else."""
    if out.exists() and not out.is_dir():
        raise ValueError(f"{out} is a file; the demo is built into a folder")
    if out.is_dir() and any(out.iterdir()) and not (out / MARKER).is_file():
        raise ValueError(
            f"{out} is not empty and is not an earlier demo build ({MARKER} is missing)"
        )


def check_public_target(out: Path) -> None:
    """Raises ValueError for a docs folder that is not empty and is not an earlier public build.
    Sphinx writes pages and never removes one, so a public build into the folder of a full build
    would keep the internal pages beside the public ones."""
    docs = out / DOCS_DIR
    if docs.is_dir() and any(docs.iterdir()) and not (docs / PUBLIC_MARK).is_file():
        raise ValueError(
            f"{docs} is not empty and is not an earlier public build ({PUBLIC_MARK} is missing): "
            "a public build goes into a new folder, so that no page of the full documentation "
            "stays in it"
        )


def check_checkout() -> None:
    """Raises ValueError where the documentation and the dashboard cannot be built from."""
    if not (DOCS / "conf.py").is_file() or not (WEB / "package.json").is_file():
        raise ValueError(
            "heartline demo build runs from a checkout of the repository (docs/ and web/)"
        )


def run(command: list[str]) -> None:
    """Run a build tool; its output is shown only when it fails."""
    done = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if done.returncode != 0:
        shown = (done.stdout + done.stderr).strip()[-2000:]
        raise ValueError(f"`{' '.join(command[:4])}` failed (exit {done.returncode}):\n{shown}")


def build_dashboard(target: Path) -> None:
    """`npm run build:demo` into `target`. Vite clears `target` first."""
    npm = shutil.which("npm")
    if npm is None:
        raise ValueError("npm is not on the path: it builds the dashboard")
    run([npm, "--prefix", str(WEB), "run", "build:demo", "--", "--outDir", str(target)])


def build_docs(target: Path, cache: Path) -> None:
    """The Sphinx site of `docs/`, strictly (any warning fails it), with its cache in `cache`."""
    sphinx = [sys.executable, "-m", "sphinx", "-W", "--keep-going", "-q", "-b", "html"]
    run([*sphinx, "-d", str(cache), str(DOCS), str(target)])


def build_site(out: Path, public: bool = False) -> Path:
    """Build the demo into the folder `out` (made when it is missing) and return its home page.
    `out` is made absolute first: Vite reads a relative `--outDir` from `web/`, not from where the
    command was run, so `build/demo` (the default) put the dashboard in `web/build/demo`.

    `public` builds the copy that can go on a public site: its documentation is the user guide and
    the reference pages only (`demo.public`), and the whole folder is scanned at the end for the
    markers of `demo.markers`. A marker raises ValueError, and the folder is left as it is, so
    it is not to be published."""
    out = out.resolve()
    check_out(out)
    check_checkout()
    if public:
        check_public_target(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_text(
        "A heartline demo build: `heartline demo build` may build into it again.\n"
    )
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        database = work / "demo.duckdb"
        build_database(database, work)
        build_dashboard(out / DASHBOARD)
        write_snapshot(database, out / DASHBOARD)
        write_sample(database, out)
        if public:
            build_public_docs(DOCS, out / DOCS_DIR)
            (out / DOCS_DIR / PUBLIC_MARK).write_text(
                "The documentation of a public demo build: its pages are listed in "
                "heartline.demo.public.\n",
                encoding="utf-8",
            )
        else:
            build_docs(out / DOCS_DIR, work / "doctrees")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    home = out / HOME
    home.write_text(home_page(public), encoding="utf-8", newline="\n")
    check_links(out)
    if public:
        check_markers(out)
    return home


def build_snapshot_only(out: Path) -> Path:
    """The snapshot alone, `demo-data.js`, from a new synthetic database, into the folder `out`."""
    if not out.is_dir():
        raise ValueError(f"no folder {out} to write demo-data.js in")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        build_database(work / "demo.duckdb", work)
        return write_snapshot(work / "demo.duckdb", out)
