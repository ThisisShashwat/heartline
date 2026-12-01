"""The documentation of the public demo (T118a): the user guide and the reference pages, and
nothing else.

`docs/` is the whole working record of the project, notes included. Those are not for a public
site, so the public site is built from a list of pages (`PAGES`) copied into a folder of their own,
with a home page and a sidebar that name only those pages. A link in one of them to a page that is
not there becomes its text, and a stretch fenced as internal is cut out (`strip_internal`). The
built site is then scanned for the markers of `markers.py`, which is the check that none of this
missed anything.
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

from heartline import __version__
from heartline.demo.markers import explain, scan_folder

GUIDE = (
    "index",
    "install",
    "import",
    "durations",
    "sessions",
    "flags",
    "privacy",
    "report",
    "dashboard",
    "cohort",
)
REFERENCE = ("cli", "formats", "schemas", "model-card")
PAGES = (*(f"guide/{name}.md" for name in GUIDE), *(f"{name}.md" for name in REFERENCE))

START, END = "<!-- internal:start -->", "<!-- internal:end -->"
# a fence on lines of its own takes its lines with it; a fence inside a line takes only its text
BLOCK = re.compile(
    rf"^{re.escape(START)}[ \t]*\n.*?^{re.escape(END)}[ \t]*(\n|\Z)", re.DOTALL | re.M
)
INLINE = re.compile(rf"[ \t]*{re.escape(START)}.*?{re.escape(END)}", re.DOTALL)
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
ENTRY = re.compile(r"\s*(?:[-*]|\d+\.) \[[^\]]+\]\(([^)\s]+)\)")  # a list entry led by a link

INDEX = """# heartline

An open-source toolkit for understanding and auditing WakaTime-compatible coding time (Hackatime,
WakaTime, Wakapi): reproduce how each server credits time, rebuild sessions, explain gaps, compare
people or projects, and see how much of the time was driven by an AI coding agent. It raises flags
that come with their innocent explanations, extracts per-session features for a classifier, and
redacts data before it is shared. It works on exports and local files and never calls a server with
anyone's API key.

This is the documentation of the demo. **New here? Start with the [user guide](guide/index.md).**
Everything the demo shows is generated data.

```{{toctree}}
:caption: User guide
:maxdepth: 1

{guide}
```

```{{toctree}}
:caption: Reference
:maxdepth: 1

{reference}
```
"""

CONF = '''"""The Sphinx configuration of the public demo's documentation (demo build --public)."""

project = "heartline"
release = "{version}"
extensions = ["myst_parser", "heartline.demo.sphinx_a11y"]
source_suffix = {{".md": "markdown"}}
root_doc = "index"
myst_heading_anchors = 4
myst_enable_extensions = ["tasklist", "strikethrough"]
nitpicky = True
html_theme = "furo"
html_title = "heartline {version}"
html_copy_source = False
html_show_sourcelink = False
'''


def strip_internal(text: str, page: str) -> str:
    """`text` without the stretches fenced between `START` and `END`. Raises ValueError for a fence
    that is opened and not closed (or the other way), which would cut too much or nothing."""
    if text.count(START) != text.count(END):
        raise ValueError(f"{page}: {text.count(START)} internal:start and {text.count(END)} end")
    return INLINE.sub("", BLOCK.sub("", text))


def target_of(link: str, page: str) -> str | None:
    """The page under `docs/` that a relative link goes to, or None for a link that goes anywhere
    else (an address, an anchor in the same page, a file that is not a page)."""
    path = link.split("#")[0]
    if not path or re.match(r"[a-z][a-z0-9+.-]*:", path):
        return None
    parts: list[str] = []
    for part in (PurePosixPath(page).parent / path).parts:
        if part == "..":
            parts and parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def unlink_missing(text: str, page: str) -> str:
    """`text` with each link to a page that is not in `PAGES` written as its words, and a list entry
    that is only such a link left out: an entry that names a page nobody can open helps no one."""

    def gone(link: str) -> bool:
        target = target_of(link, page)
        return target is not None and target.endswith(".md") and target not in PAGES

    kept = []
    for line in text.split("\n"):
        entry = ENTRY.match(line)
        if not (entry and gone(entry[1])):
            kept.append(LINK.sub(lambda m: m[1] if gone(m[2]) else m[0], line))
    return "\n".join(kept)


def write_sources(docs: Path, target: Path) -> None:
    """The public pages, fenced stretches cut and links made whole, with a home page and a
    configuration, into the folder `target`."""
    for page in PAGES:
        text = (docs / page).read_text(encoding="utf-8")
        out = target / page
        out.parent.mkdir(parents=True, exist_ok=True)
        public = unlink_missing(strip_internal(text, page), page)
        out.write_text(public, encoding="utf-8", newline="\n")
    names = lambda pages: "\n".join(Path(p).with_suffix("").as_posix() for p in pages)  # noqa: E731
    (target / "index.md").write_text(
        INDEX.format(
            guide=names(p for p in PAGES if p.startswith("guide/")),
            reference=names(p for p in PAGES if not p.startswith("guide/")),
        ),
        encoding="utf-8",
        newline="\n",
    )
    (target / "conf.py").write_text(CONF.format(version=__version__), encoding="utf-8")


def build_public_docs(docs: Path, target: Path) -> None:
    """The Sphinx site of the public pages into `target`, strictly: a warning fails it."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        source = Path(tmp) / "source"
        write_sources(docs, source)
        sphinx = [sys.executable, "-m", "sphinx", "-W", "--keep-going", "-q", "-b", "html"]
        done = subprocess.run(
            [*sphinx, "-d", str(Path(tmp) / "doctrees"), str(source), str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    if done.returncode != 0:
        shown = (done.stdout + done.stderr).strip()[-2000:]
        raise ValueError(
            f"the public documentation did not build (exit {done.returncode}):\n{shown}"
        )


def check_markers(site: Path) -> None:
    """Raises ValueError naming each file and kind of marker found anywhere under `site`."""
    hits = scan_folder(site)
    if hits:
        raise ValueError(explain(hits))
