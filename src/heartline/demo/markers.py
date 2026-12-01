"""What must never reach a public copy of the demo (backlog T118a).

The public demo is the user guide and the reference pages with the dashboard and a sample report,
all over generated data. The repository's other pages are the author's working notes: they hold a
name, a home folder, the organisation the work is done for, the log of agent runs, the process that
launched them and the numbers of a real account. A built folder is scanned for every marker below,
and a hit fails the build and says which file and which marker, never the text around it.

The markers are in this one place, so that the scan, its tests and docs/demo.md agree.
"""

import re
import zlib
from dataclasses import dataclass
from pathlib import Path

# Figures of the author's real account, as docs/export-check.md and docs/signals.md print
# them (a test finds each there, so the list cannot go stale unnoticed). They are looked for in
# prose only (see `PROSE`): in a script of generated numbers two small ones side by side spell one.
REAL_FIGURES = ("109,790", "7,464", "14,321", "39,600", "48,405", "33.869", "33.923", "17.426")

# Files that hold prose; the real account's figures are looked for in these. Any other file that is
# not binary (the dashboard's script, the snapshot) is still scanned for every other marker.
PROSE = {".html", ".md", ".txt", ".rst", ".xml", ".inv"}
BINARY = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".ttf", ".eot", ".zip", ".gz"}


@dataclass(frozen=True)
class Marker:
    name: str  # what the error says: the kind of marker, never the text that matched
    pattern: re.Pattern[str]
    example: str  # a text the pattern finds, which the tests use
    prose_only: bool = False


def marker(name: str, regex: str, example: str, prose_only: bool = False) -> Marker:
    return Marker(name, re.compile(regex, re.IGNORECASE), example, prose_only)


def figure(text: str) -> str:
    """A figure as a pattern that does not match inside a longer number: no digit, comma or point
    in front of it, and no digit, or comma and digit, after it."""
    return rf"(?<![\d,.]){re.escape(text)}(?!\d|,\d)"


MARKERS = (
    marker("the author's name", r"the author|author", "The author"),
    marker("the author's account name", r"me|thisisshashwat", "C:/x/me"),
    marker("a Windows home folder", r"[a-z]:[\\/]+users\b", r"C:\Users\someone"),
    marker("the organisation the work is for", r"hack\s*club\s*the team", "The team"),
    marker("the log of agent runs", r"runs\.jsonl", "runs.jsonl"),
    marker("the scheduler", r"scheduler", "an scheduler relaunched workers"),
    marker("the real project", r"\b1x8\b", "the project heartline"),
    marker(
        "the real export's reports",
        r"data|signals|export-check|transcript-check|hackatime-export\.zip",
        "docs/signals.md",
    ),
    marker("a figure of the real account", "|".join(map(figure, REAL_FIGURES)), "7,464 rows", True),
)


@dataclass(frozen=True)
class Hit:
    path: str  # relative to the scanned folder, with forward slashes
    marker: str


def find(text: str, prose: bool = True) -> list[str]:
    """The names of the markers `text` holds. `prose` is whether the file holds prose."""
    return [m.name for m in MARKERS if (prose or not m.prose_only) and m.pattern.search(text)]


def text_of(path: Path) -> str:
    """The file as text; an Intersphinx inventory is compressed after four header lines."""
    data = path.read_bytes()
    if path.name == "objects.inv":
        head = b"\n".join(data.split(b"\n", 4)[:4]) + b"\n"
        data = head + zlib.decompress(data[len(head) :])
    return data.decode("utf-8", errors="replace")


def scan_folder(root: Path) -> list[Hit]:
    """Every marker in every file under `root`, a binary file left out, in path order."""
    hits = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() not in BINARY:
            names = find(text_of(path), path.suffix.lower() in PROSE)
            relative = path.relative_to(root).as_posix()
            hits += [Hit(relative, name) for name in names]
    return hits


def explain(hits: list[Hit], shown: int = 20) -> str:
    """The error for a build that found markers: where, and which kind, never what."""
    lines = [f"  {hit.path}: {hit.marker}" for hit in hits[:shown]]
    more = [f"  and {len(hits) - shown} more"] if len(hits) > shown else []
    head = f"the public demo holds {len(hits)} personal or internal marker(s): do not publish it:"
    return "\n".join([head, *lines, *more])
