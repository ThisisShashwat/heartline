"""The heartbeat export, redacted by default (architecture.md section 9, T055).

The database keeps raw data and this reads it: the rows of one subject go through the
pseudonymiser into a temporary table, and that table is written to a Parquet or JSON file with a
report beside it (`out.parquet` and `out.parquet.report.json`). Stored heartbeats are never
changed. Every column keeps its name, so a redacted file reads back as heartbeats, less the two
columns that are dropped.

The pseudonymiser is Python and a row is SQL, so each identifying column's distinct values are
pseudonymised once, loaded as a small mapping table through JSON (DuckDB's Python functions need
numpy, which this package does not depend on) and joined back.

With `redaction=None` the rows are written as stored, `subject` and `dedupe_key` included, and the
report says so. The caller owns the warning to print (the command does).
"""

import json
from collections.abc import Callable, Collection
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import duckdb

from heartline import __version__
from heartline.privacy.fields import CLASSES
from heartline.privacy.pseudonymize import DEFAULT_BRANCHES, LAST_PROJECT, Pseudonymizer
from heartline.privacy.salt import salt_id
from heartline.privacy.scan import (
    LeakFound,
    Scan,
    computer_names,
    kept_words,
    scan_relation,
    stored_names,
)
from heartline.privacy.tables import create_table
from heartline.store.queries import resolve_subject

REDACTED = "hl_redacted"
FORMATS = {".parquet": "FORMAT parquet, COMPRESSION zstd", ".json": "FORMAT json, ARRAY true"}
REPORT_SUFFIX = ".report.json"

DROPPED = ("dedupe_key", "source_row_id")
PSEUDONYMISED = (
    "subject",
    "entity",
    "project",
    "branch",
    "machine",
    "ai_session",
    "dependencies",
)
TREATMENTS = dict.fromkeys(CLASSES["heartbeats"], "kept")
TREATMENTS |= dict.fromkeys(DROPPED, "dropped")
TREATMENTS |= dict.fromkeys(PSEUDONYMISED, "pseudonymised")
TREATMENTS["user_agent"] = "reduced"

# Columns whose distinct values are mapped one to one, as `column -> the Pseudonymizer field`.
WHOLE_VALUE_FIELDS = {
    "project": "project",
    "branch": "branch",
    "machine": "machine",
    "ai_session": "ai_session",
}


@dataclass(frozen=True)
class Redaction:
    """How to redact: the salt, the branch names to keep and, optionally, a label that replaces
    the subject's pseudonym."""

    salt: bytes
    branches: Collection[str] = DEFAULT_BRANCHES
    subject_label: str | None = None


@dataclass(frozen=True)
class Exported:
    subject: str  # as written to the file
    path: Path
    report_path: Path
    rows: int
    redacted: bool


def export_heartbeats(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    path: Path,
    redaction: Redaction | None,
    overwrite: bool = False,
) -> Exported:
    """Write the heartbeats of `subject` (the only stored one when None) to `path`, a `.parquet` or
    `.json` file, and the report beside it. `redaction=None` writes them as stored.

    Raises ValueError for a name that is neither, a missing folder, a file or report that exists
    (unless `overwrite`), an unknown subject or a salt that is too short. Nothing is written then.
    """
    report_path = _check_destination(path, overwrite)
    subject = resolve_subject(con, subject)
    if redaction is None:
        return _export_raw(con, subject, path, report_path)
    pseudonymizer = Pseudonymizer(redaction.salt, redaction.branches)
    written = redaction.subject_label or pseudonymizer.whole("subject", subject)
    with closing(con.cursor()) as cursor:
        _redact(cursor, subject, pseudonymizer, written)
        columns = _column_report(cursor)
        scan = _scan(cursor, subject, redaction)  # raises before the first byte is written
        rows = _write(cursor, f"SELECT * FROM {REDACTED} ORDER BY time, seq", path)
    report = {
        "heartline_version": __version__,
        "redacted": True,
        "format": path.suffix[1:],
        "rows": rows,
        "subject": written,
        "salt_id": salt_id(redaction.salt),
        "options": {
            "subject_label": redaction.subject_label,
            "branch_allow_list": sorted(redaction.branches),
        },
        "dropped": list(DROPPED),
        "columns": columns,
        "scan": scan.summary(),
    }
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return Exported(written, path, report_path, rows, True)


def _check_destination(path: Path, overwrite: bool) -> Path:
    """The report's path, after the checks that need no database."""
    if path.suffix not in FORMATS:
        raise ValueError(f"{path.name} must end in .parquet or .json")
    if not path.parent.is_dir():
        raise ValueError(f"no directory {path.parent} to write {path.name} in")
    report_path = path.with_name(path.name + REPORT_SUFFIX)
    for existing in (path, report_path):
        if existing.exists() and not overwrite:
            raise ValueError(f"{existing} exists; pass --overwrite to replace it")
    return report_path


def _export_raw(
    con: duckdb.DuckDBPyConnection, subject: str, path: Path, report_path: Path
) -> Exported:
    query = f"SELECT * FROM heartbeats WHERE subject = {_literal(subject)} ORDER BY time, seq"
    with closing(con.cursor()) as cursor:
        rows = _write(cursor, query, path)
    report = {
        "heartline_version": __version__,
        "redacted": False,
        "format": path.suffix[1:],
        "rows": rows,
        "subject": subject,
    }
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return Exported(subject, path, report_path, rows, False)


def _redact(
    cursor: duckdb.DuckDBPyConnection,
    subject: str,
    pseudonymizer: Pseudonymizer,
    written_subject: str,
) -> None:
    """`REDACTED`, a temporary table of the subject's rows with each column treated."""
    where = f"subject = {_literal(subject)}"
    _map(
        cursor,
        "entity",
        f"SELECT DISTINCT entity, type FROM heartbeats WHERE {where} AND entity IS NOT NULL",
        pseudonymizer.entity,
        keys=2,
    )
    for column, field in WHOLE_VALUE_FIELDS.items():
        keys_sql = (
            f"SELECT DISTINCT {column} FROM heartbeats WHERE {where} AND {column} IS NOT NULL"
        )
        _map(cursor, column, keys_sql, _whole(pseudonymizer, field))
    _map(
        cursor,
        "user_agent",
        f"SELECT DISTINCT user_agent FROM heartbeats WHERE {where} AND user_agent IS NOT NULL",
        pseudonymizer.user_agent,
    )
    _map(
        cursor,
        "dependency",
        f"SELECT DISTINCT unnest(dependencies) FROM heartbeats WHERE {where}",
        _whole(pseudonymizer, "dependency"),
    )
    expressions = {
        "subject": _literal(written_subject),
        "entity": "hl_map_entity.v",
        "dependencies": "list_transform(h.dependencies, lambda d: hl_dependencies.mapping[d])",
        "user_agent": "hl_map_user_agent.v",
    } | {column: f"hl_map_{column}.v" for column in WHOLE_VALUE_FIELDS}
    select = ", ".join(
        f"{expressions.get(column, f'h.{column}')} AS {column}"
        for column, treatment in TREATMENTS.items()
        if treatment != "dropped"
    )
    joins = " ".join(
        f"LEFT JOIN hl_map_{column} ON h.{column} = hl_map_{column}.k1"
        for column in (*WHOLE_VALUE_FIELDS, "user_agent")
    )
    entity_join = "LEFT JOIN hl_map_entity ON h.entity = hl_map_entity.k1"
    entity_join += " AND h.type IS NOT DISTINCT FROM hl_map_entity.k2"
    dependencies = "SELECT map(list(k1), list(v)) AS mapping FROM hl_map_dependency"
    cursor.execute(
        f"CREATE TEMP TABLE {REDACTED} AS SELECT {select} FROM heartbeats h {entity_join} {joins} "
        f"CROSS JOIN ({dependencies}) hl_dependencies WHERE h.{where}"
    )


def _scan(cursor: duckdb.DuckDBPyConnection, subject: str, redaction: Redaction) -> Scan:
    """The leak scan of the redacted table (privacy/scan.py). Raises LeakFound, which names the
    columns and kinds and no value, so that nothing is written. What the redaction keeps on
    purpose (the branch allow-list, the last-project placeholder, a caller's label) is no leak."""
    kept = {*redaction.branches, LAST_PROJECT}
    if redaction.subject_label is not None:
        kept.add(redaction.subject_label)
    names = stored_names(cursor, subject, kept, kept_words(cursor, REDACTED))
    result = scan_relation(cursor, REDACTED, {**names, **computer_names()})
    if not result.clean:
        raise LeakFound(result.hits)
    return result


def _whole(pseudonymizer: Pseudonymizer, field: str) -> Callable[[str], str | None]:
    return lambda value: pseudonymizer.whole(field, value)


def _map(
    cursor: duckdb.DuckDBPyConnection,
    name: str,
    keys_sql: str,
    convert: Callable[..., str | None],
    keys: int = 1,
) -> None:
    """A temporary table `hl_map_<name>(k1, .., v)` of the distinct keys `keys_sql` selects and what
    `convert` makes of each. It goes in through one JSON text, which needs no numpy and takes under
    a second for 200,000 keys."""
    pairs = [[*row, convert(*row)] for row in cursor.execute(keys_sql).fetchall()]
    names = [*(f"k{n}" for n in range(1, keys + 1)), "v"]
    create_table(cursor, f"hl_map_{name}", names, pairs)


def _column_report(cursor: duckdb.DuckDBPyConnection) -> dict[str, dict]:
    """For each exported column: its treatment, how many rows have a value, how many distinct
    values, and how many differ from what is stored (what the treatment changed)."""
    columns = [column for column, treatment in TREATMENTS.items() if treatment != "dropped"]
    aggregates = []
    for column in columns:
        aggregates += [f"count(r.{column})", f"count(DISTINCT r.{column})"]
        changed = f"count(*) FILTER (WHERE r.{column} IS DISTINCT FROM h.{column})"
        aggregates.append("0" if TREATMENTS[column] == "kept" else changed)
    (row,) = cursor.execute(
        f"SELECT {', '.join(aggregates)} FROM {REDACTED} r JOIN heartbeats h USING (seq)"
    ).fetchall()
    return {
        column: dict(
            zip(
                ("treatment", "values", "distinct", "changed"),
                (TREATMENTS[column], *row[3 * n : 3 * n + 3]),
                strict=True,
            )
        )
        for n, column in enumerate(columns)
    }


def _write(cursor: duckdb.DuckDBPyConnection, query: str, path: Path) -> int:
    copy = f"COPY ({query}) TO {_literal(path.as_posix())} ({FORMATS[path.suffix]})"
    ((rows,),) = cursor.execute(copy).fetchall()
    return rows


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"
