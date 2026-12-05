"""The leak scan (architecture.md section 9, T056): is anything that names a person or a project
still in a file that is about to leave the machine?

Two passes over the text values of a relation. **The literal pass** looks, without regard to case,
for each stored name that must not get out: the subject, project, branch, machine and session
values, a file's directory and file names, a URL's host, and the user name and host name of this
computer. **The pattern pass** looks for the shapes of things that identify whatever their value:
an email address, an IP address, `C:\\Users\\<name>`, `/home/<name>`, a WakaTime API key, a long
hex or base64 token and a URL with a query string.

Before either, every pseudonym (`seg-` and sixteen hex digits, and the other tags) is cut out of
each value, so what is matched is only the text that no pseudonym explains: the kept extension, the
user agent's products, the structural columns. That is what keeps a name of four hex letters from
"matching" a pseudonym by chance, and it keeps the literal pass fast: it joins the distinct
leftovers, not the rows.

A hit names the column, the kind and how many values matched, never the value, so a message or a
report cannot spread what it found. Any hit is a failure (`LeakFound`).
"""

import getpass
import re
import socket
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

import duckdb

from heartline.privacy.pseudonymize import (
    DRIVE,
    HOST_TYPES,
    PATH_TYPES,
    SEPARATORS,
    TAGS,
    host_of,
)
from heartline.privacy.tables import create_table
from heartline.privacy.useragent import reduce_user_agent

MIN_NEEDLE = 4  # a shorter name is in too many ordinary words to be told apart from them
NEEDLES = "hl_needles"
VALUES = "hl_scan_values"
USER_KIND = "this computer's user name"
HOST_KIND = "this computer's host name"
COMPUTER_KINDS = frozenset({USER_KIND, HOST_KIND})
PSEUDONYM = "(" + "|".join(sorted(TAGS.values())) + ")-[0-9a-f]{16}"

# Directory and file names that are words of the trade and not anybody's: a folder called `tests`
# is not a leak, and would be a hit in the category "running tests". Kept values of the language,
# category, editor and similar columns are added to these when a scan runs.
COMMON_SEGMENTS = frozenset(
    {"src", "lib", "libs", "test", "tests", "index", "main", "app", "apps", "core", "docs", "doc"}
    | {"bin", "build", "dist", "node_modules", "vendor", "include", "package", "packages"}
    | {"config", "configs", "public", "static", "assets", "components", "utils", "helpers"}
    | {"scripts", "examples", "example", "target", "venv", "python", "readme", "license"}
    | {"home", "users"}
)
VOCABULARY_COLUMNS = (
    "type",
    "category",
    "language",
    "editor",
    "operating_system",
    "ai_model",
    "origin",
    "source_format",
    "ai_subscription_plan",
)
WORD = re.compile(r"[a-z0-9]+")
EXTENSION = r"\.([A-Za-z0-9]{1,10})$"  # what the redaction keeps of a file name (pseudonymize.py)

PATTERNS = {
    "an email address": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}",
    "an IPv4 address": (
        r"(^|[^0-9A-Za-z./-])((25[0-5]|2[0-4][0-9]|1?[0-9]{1,2})\.){3}"
        r"(25[0-5]|2[0-4][0-9]|1?[0-9]{1,2})($|[^0-9A-Za-z./-])"
    ),
    # Full form, or compressed with a group beside the `::`: a bare `::` and `std::string` are not.
    "an IPv6 address": (
        r"(?i)(^|[^0-9a-z:])("
        r"([0-9a-f]{1,4}:){7}[0-9a-f]{1,4}"
        r"|[0-9a-f]{1,4}(:[0-9a-f]{1,4}){0,6}::([0-9a-f]{1,4}(:[0-9a-f]{1,4}){0,6})?"
        r"|::[0-9a-f]{1,4}(:[0-9a-f]{1,4}){0,6}"
        r")($|[^0-9a-z:])"
    ),
    "a Windows user folder": r"(?i)[a-z]:[\\/]+users[\\/]+[^\\/\s]+",
    "a home folder": r"(?i)(^|[^A-Za-z0-9_])/(home|users)/[^/\s]+",
    "a WakaTime API key": (
        r"(?i)waka_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    ),
    "a long hex token": r"[0-9A-Fa-f]{32,}",
    "a long base64 token": r"[A-Za-z0-9+/_-]{40,}={0,2}",
    "a URL with a query string": r"[A-Za-z][A-Za-z0-9+.-]*://[^\s?]*\?\S",
}
# Column types whose text can hold a name. Numbers, booleans and times cannot, and `time` alone has
# a distinct value per row.
TEXT_TYPES = ("VARCHAR", "JSON", "STRUCT", "MAP", "UNION")


@dataclass(frozen=True)
class Hit:
    column: str
    kind: str  # "a stored value", "a path segment", "an email address", ...
    values: int  # distinct values of the column that matched


@dataclass(frozen=True)
class Scan:
    values: int  # distinct (column, text) pairs checked
    needles: int  # distinct literals looked for
    stored: int  # of those, the ones that are stored names: what is left when the computer's go
    patterns: int
    hits: tuple[Hit, ...]

    @property
    def clean(self) -> bool:
        return not self.hits

    def summary(self) -> dict[str, int]:
        return {
            "values_checked": self.values,
            "literals": self.needles,
            "patterns": self.patterns,
            "hits": len(self.hits),
        }


class LeakFound(ValueError):
    """What a scan found, as an error a command prints. It names columns and kinds, never values."""

    def __init__(self, hits: Collection[Hit]):
        found = "; ".join(f"column {h.column}: {h.values} value(s) hold {h.kind}" for h in hits)
        super().__init__(f"the scan found what must not get out ({found}). Nothing was written.")
        self.hits = tuple(hits)


def stored_names(
    cursor: duckdb.DuckDBPyConnection,
    subject: str,
    kept: Collection[str],
    vocabulary: Collection[str],
) -> dict[str, set[str]]:
    """The literals to look for, by kind, from what is stored for `subject`. `kept` are values the
    redaction leaves as they are on purpose (`main`, the last-project placeholder), and
    `vocabulary` are the words the export keeps (`kept_words`). A file or library name is not looked
    for when it is a folder name of the trade or only a part of those words: a file called
    `claude.py` is no leak beside the editor `claude-code`. A source row id is not looked for at
    all, since no export holds it."""
    names: dict[str, set[str]] = {"a stored value": {subject}, "a path segment": set()}
    names["a stored value"] |= _distinct(cursor, subject, "project", "branch", "machine")
    names["a stored value"] |= _distinct(cursor, subject, "ai_session")
    words = {token for word in vocabulary for token in WORD.findall(word.lower())}
    libraries = {
        value
        for (value,) in cursor.execute(
            "SELECT DISTINCT unnest(dependencies) FROM heartbeats WHERE subject = ?", [subject]
        ).fetchall()
    }
    rows = cursor.execute(
        "SELECT DISTINCT entity, type FROM heartbeats WHERE subject = ? AND entity IS NOT NULL",
        [subject],
    ).fetchall()
    allowed = COMMON_SEGMENTS | {word.lower() for word in vocabulary}
    segments: set[str] = set()
    for entity, kind in rows:
        if kind in PATH_TYPES:
            segments |= _segments(entity) - allowed
        elif kind in HOST_TYPES:
            names["a stored value"].add(host_of(entity))
        else:
            names["a stored value"].add(entity)
    names["a stored value"] |= {name for name in libraries if not _inside(name, words)}
    names["a path segment"] = {name for name in segments if not _inside(name, words)}
    names["a stored value"] -= set(kept)
    return names


def computer_names() -> dict[str, set[str]]:
    """This computer's user name and host name, which no export should carry."""
    return {USER_KIND: _user_names(), HOST_KIND: _host_names()}


def scan_relation(
    cursor: duckdb.DuckDBPyConnection, relation: str, names: Mapping[str, Collection[str]]
) -> Scan:
    """Scan every text column of `relation` (a table or view on `cursor`) for `names` and for the
    shapes in `PATTERNS`."""
    values = _load_values(cursor, relation)
    needles, stored = _load_needles(cursor, names)
    hits = [
        Hit(column, kind, count)
        for column, kind, count in cursor.execute(
            f"SELECT v.col, n.kind, count(DISTINCT v.text) FROM {VALUES} v "
            f"JOIN {NEEDLES} n ON contains(v.lowered, n.needle) GROUP BY v.col, n.kind "
            "ORDER BY v.col, n.kind"
        ).fetchall()
    ]
    for kind, pattern in PATTERNS.items():
        found = cursor.execute(
            f"SELECT col, count(DISTINCT text) FROM {VALUES} WHERE regexp_matches(text, ?) "
            "GROUP BY col ORDER BY col",
            [pattern],
        ).fetchall()
        hits += [Hit(column, kind, count) for column, count in found]
    return Scan(values, needles, stored, len(PATTERNS), tuple(hits))


def kept_words(cursor: duckdb.DuckDBPyConnection, relation: str) -> set[str]:
    """The words of the trade in `relation`: the distinct values of its structural columns, the
    user agents as an export keeps them (the products and the platform, `useragent.py`) and the
    extensions of its entities, which the redaction keeps."""
    present = {name for name, *_ in cursor.execute(f"DESCRIBE {relation}").fetchall()}
    words: set[str] = set()
    for column in (c for c in VOCABULARY_COLUMNS if c in present):
        rows = cursor.execute(
            f"SELECT DISTINCT {column} FROM {relation} WHERE {column} IS NOT NULL"
        )
        words |= {str(value) for (value,) in rows.fetchall()}
    if "user_agent" in present:
        rows = cursor.execute(
            f"SELECT DISTINCT user_agent FROM {relation} WHERE user_agent IS NOT NULL"
        )
        words |= {reduced for (text,) in rows.fetchall() if (reduced := reduce_user_agent(text))}
    if "entity" in present:
        rows = cursor.execute(
            f"SELECT DISTINCT regexp_extract(entity, ?, 1) FROM {relation} "
            "WHERE entity IS NOT NULL",
            [EXTENSION],
        )
        words |= {extension for (extension,) in rows.fetchall() if extension}
        words.add(DRIVE)  # the redaction's own stand-in for a drive, kept in every path
    return words


def load_file(cursor: duckdb.DuckDBPyConnection, path: Path, relation: str) -> None:
    """A Parquet or JSON file as the temporary table `relation`. Raises ValueError for any other
    name, so a file the scan cannot read is never reported clean."""
    readers = {".parquet": "read_parquet", ".json": "read_json_auto"}
    if path.suffix not in readers:
        raise ValueError(f"{path.name} must end in .parquet or .json to be scanned")
    try:
        cursor.execute(
            f"CREATE TEMP TABLE {relation} AS SELECT * FROM {readers[path.suffix]}(?)",
            [path.as_posix()],
        )
    except duckdb.Error as error:
        first = str(error).strip().splitlines()[0]
        raise ValueError(f"cannot read {path} as {path.suffix[1:]}: {first}") from None


def _distinct(cursor: duckdb.DuckDBPyConnection, subject: str, *columns: str) -> set[str]:
    found: set[str] = set()
    for column in columns:
        rows = cursor.execute(
            f"SELECT DISTINCT {column} FROM heartbeats WHERE subject = ? AND {column} IS NOT NULL",
            [subject],
        ).fetchall()
        found |= {value for (value,) in rows}
    return found


def _segments(path: str) -> set[str]:
    """The directory names, file name and file stem of a path, lower case, that are worth looking
    for: at least `MIN_NEEDLE` characters and no dot-only segment."""
    parts = [part.lower() for part in SEPARATORS.split(path) if part not in ("", ".", "..")]
    stems = [part.rsplit(".", 1)[0] for part in parts[-1:] if "." in part]
    return {part for part in (*parts, *stems) if len(part) >= MIN_NEEDLE}


def _inside(name: str, words: Collection[str]) -> bool:
    """Whether every alphanumeric part of `name` is inside one of `words` (lower case): `time` is
    in `wakatime`, and `claude-code-wakatime` in `claude`, `code` and `wakatime`."""
    return all(any(part in word for word in words) for part in WORD.findall(name.lower()))


def _user_names() -> set[str]:
    try:
        return {getpass.getuser()}
    except (OSError, KeyError, ImportError):
        return set()


def _host_names() -> set[str]:
    name = socket.gethostname()
    return {name, name.split(".")[0]} if name else set()


def _load_values(cursor: duckdb.DuckDBPyConnection, relation: str) -> int:
    """`VALUES(col, text, lowered)`: the distinct texts of the text columns of `relation`, with
    the pseudonyms cut out. Returns how many there are."""
    columns = [
        name
        for name, kind, *_ in cursor.execute(f"DESCRIBE {relation}").fetchall()
        if kind.startswith(TEXT_TYPES) or "VARCHAR" in kind
    ]
    cursor.execute(
        f"CREATE OR REPLACE TEMP TABLE {VALUES} (col VARCHAR, text VARCHAR, lowered VARCHAR)"
    )
    for column in columns:
        cursor.execute(
            f"INSERT INTO {VALUES} SELECT DISTINCT CAST(? AS VARCHAR), text, lower(text) FROM "
            f"(SELECT regexp_replace(CAST(\"{column}\" AS VARCHAR), ?, '', 'g') AS text "
            f"FROM {relation} WHERE \"{column}\" IS NOT NULL) WHERE text <> ''",
            [column, PSEUDONYM],
        )
    ((count,),) = cursor.execute(f"SELECT count(*) FROM {VALUES}").fetchall()
    return count


def _load_needles(
    cursor: duckdb.DuckDBPyConnection, names: Mapping[str, Collection[str]]
) -> tuple[int, int]:
    """The literals as the table `NEEDLES`. Returns how many distinct ones there are, and how many
    of those are stored names and not this computer's: the first depends on the machine the scan
    runs on (a Mac's host name has two forms), the second only on the data."""
    pairs = {(kind, name.lower()) for kind, values in names.items() for name in values}
    rows = [
        [kind, name]
        for kind, name in sorted(pairs)
        if len(name) >= MIN_NEEDLE and not name.isdigit()  # a number names nobody
    ]
    cursor.execute(f"DROP TABLE IF EXISTS {NEEDLES}")
    create_table(cursor, NEEDLES, ["kind", "needle"], rows)
    stored = {name for kind, name in rows if kind not in COMPUTER_KINDS}
    return len({name for _, name in rows}), len(stored)
