"""Text that must not reach a public copy of heartline, and the scans that look for it (T118a, T125).

A public copy is the code, the user guide and the reference pages, with a demo built from generated
data. The repository also holds working notes (the run logs, plans and checks that name a person, a
machine, an organisation or a private account), listed one path or glob a line in
`internal-paths.txt` at the root. Two scans look for what must not leak:

- `scan_folder`: every file of a built folder (the public demo), for every marker;
- `scan_tree`: every file of the repository that `internal-paths.txt` does not list, for every
  marker.

A hit names the file and the kind of marker, never the text around it. The markers themselves are a
list in `internal-markers.toml`, which is one of the listed paths: a copy without it has no markers
and scans nothing. `find` and the scans take a list, so a test can bring its own.
"""

import re
import subprocess
import tomllib
import zlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

ROOT = Path(__file__).parents[3]
MARKER_FILE = "internal-markers.toml"
PATHS_FILE = "internal-paths.txt"

# Files that hold prose; a marker that is `prose_only` (a figure) is looked for in these. Any other
# file that is not binary (the dashboard's script, the snapshot) is still scanned for every other
# marker, because in a script of generated numbers two small ones side by side spell a figure.
PROSE = {".html", ".md", ".txt", ".rst", ".xml", ".inv"}
BINARY = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".ttf", ".eot", ".zip", ".gz"}


@dataclass(frozen=True)
class Marker:
    name: str  # what the error says: the kind of marker, never the text that matched
    kind: str  # the class of the marker: motive, built, personal or words
    pattern: re.Pattern[str]
    examples: tuple[str, ...]  # texts the pattern finds, which the tests use
    prose_only: bool = False


@dataclass(frozen=True)
class Hit:
    path: str  # relative to the scanned folder, with forward slashes
    marker: str


def marker(
    name: str, kind: str, regex: str, examples: Iterable[str], prose_only: bool = False
) -> Marker:
    return Marker(name, kind, re.compile(regex, re.IGNORECASE), tuple(examples), prose_only)


def load_markers(root: Path = ROOT) -> tuple[Marker, ...]:
    """The markers of `internal-markers.toml` under `root`; none when the file is not there."""
    path = root / MARKER_FILE
    if not path.is_file():
        return ()
    with path.open("rb") as stream:
        entries = tomllib.load(stream).get("marker", [])
    return tuple(
        marker(e["name"], e["class"], e["pattern"], e["examples"], e.get("prose_only", False))
        for e in entries
    )


MARKERS = load_markers()


def find(text: str, prose: bool = True, markers: Sequence[Marker] | None = None) -> list[str]:
    """The names of the markers `text` holds. `prose` is whether the file holds prose."""
    return [
        m.name
        for m in (MARKERS if markers is None else markers)
        if (prose or not m.prose_only) and m.pattern.search(text)
    ]


def text_of(path: Path) -> str:
    """The file as text; an Intersphinx inventory is compressed after four header lines."""
    data = path.read_bytes()
    if path.name == "objects.inv":
        head = b"\n".join(data.split(b"\n", 4)[:4]) + b"\n"
        data = head + zlib.decompress(data[len(head) :])
    return data.decode("utf-8", errors="replace")


def scan_files(
    root: Path, files: Iterable[str], markers: Sequence[Marker] | None = None
) -> list[Hit]:
    """Every marker in the path and the content of each of `files` (relative to `root`), a binary
    file's content left out, in the order given."""
    hits = []
    for relative in files:
        path = root / relative
        prose = path.suffix.lower() in PROSE
        names = find(relative, False, markers)
        if path.is_file() and path.suffix.lower() not in BINARY:
            names += find(text_of(path), prose, markers)
        hits += [Hit(relative, name) for name in dict.fromkeys(names)]
    return hits


def scan_folder(root: Path, markers: Sequence[Marker] | None = None) -> list[Hit]:
    """Every marker in every file under `root`, a binary file left out, in path order."""
    files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
    return scan_files(root, files, markers)


def internal_patterns(root: Path = ROOT) -> list[str]:
    """The lines of `internal-paths.txt`: a path, a folder (ending in `/`) or a glob each. A copy
    without the file has none."""
    path = root / PATHS_FILE
    if not path.is_file():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def is_internal(path: str, patterns: Iterable[str]) -> bool:
    """Whether `path` (relative, forward slashes) is one `patterns` list. A folder takes everything
    under it; a glob's `*` also crosses a `/`."""
    return any(path.startswith(p) if p.endswith("/") else fnmatchcase(path, p) for p in patterns)


def unmatched(patterns: Iterable[str], files: Sequence[str]) -> list[str]:
    """The patterns that no file of `files` matches: a path that is gone or a glob that is empty."""
    return [p for p in patterns if not any(is_internal(f, [p]) for f in files)]


def tree_files(root: Path = ROOT) -> list[str]:
    """The repository's files, relative with forward slashes: the tracked ones and the ones git
    does not ignore, so a new file is scanned before it is committed."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout
    names = {name for name in listed.decode("utf-8").split("\0") if name}
    return sorted(name for name in names if (root / name).is_file())


def scan_tree(root: Path = ROOT, markers: Sequence[Marker] | None = None) -> list[Hit]:
    """Every marker in the repository outside the paths of `internal-paths.txt`."""
    patterns = internal_patterns(root)
    public = [name for name in tree_files(root) if not is_internal(name, patterns)]
    return scan_files(root, public, markers)


def explain(hits: list[Hit], shown: int = 20, where: str = "the public demo") -> str:
    """The error for a scan that found markers: where, and which kind, never what."""
    lines = [f"  {hit.path}: {hit.marker}" for hit in hits[:shown]]
    more = [f"  and {len(hits) - shown} more"] if len(hits) > shown else []
    head = f"{where} holds {len(hits)} personal or internal marker(s): do not publish it:"
    return "\n".join([head, *lines, *more])
