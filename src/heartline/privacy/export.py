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
from typing import NamedTuple

import duckdb

from heartline import __version__
from heartline.model.time import EPOCH_MAX, EPOCH_MIN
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
from heartline.privacy.tables import map_values
from heartline.store.queries import resolve_subject

REDACTED = "hl_redacted"
FORMATS = {".parquet": "FORMAT parquet, COMPRESSION zstd", ".json": "FORMAT json, ARRAY true"}
REPORT_SUFFIX = ".report.json"
WEEK_S = 7 * 24 * 3600
TIME_COLUMNS = ("time", "created_at")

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
    """How to redact: the salt, the branch names to keep, optionally a label that replaces the
    subject's pseudonym, and the two opt-in changes to the times: a shift by whole weeks (which
    keeps the weekday and the gaps) and a cut to whole seconds."""

    salt: bytes
    branches: Collection[str] = DEFAULT_BRANCHES
    subject_label: str | None = None
    shift_weeks: int = 0
    whole_seconds: bool = False

    def __post_init__(self):
        if isinstance(self.shift_weeks, bool) or not isinstance(self.shift_weeks, int):
            raise ValueError(f"shift_weeks is a whole number of weeks, not {self.shift_weeks!r}")

    def time_sql(self, expression: str) -> str:
        """`expression`, a time in epoch seconds, shifted and cut as asked. NULL stays NULL."""
        if self.shift_weeks:
            expression = f"({expression} + {self.shift_weeks * WEEK_S})"
        return f"floor({expression})" if self.whole_seconds else expression

    @property
    def time_treatment(self) -> str:
        changes = [
            *(["shifted"] if self.shift_weeks else []),
            *(["truncated"] * self.whole_seconds),
        ]
        return " and ".join(changes) or "kept"

    @property
    def time_report(self) -> dict[str, bool]:
        """What the report says of the times. Whether they were shifted, never by how many weeks:
        the amount would let a reader undo it."""
        return {"shifted": bool(self.shift_weeks), "whole_seconds": self.whole_seconds}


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
        query = _redaction_query(cursor, subject, pseudonymizer, written, redaction)
        columns = _column_report(cursor, _treatments(redaction), query)  # before the table exists
        _redact(cursor, query, redaction)
        scan = scan_redacted(cursor, REDACTED, subject, redaction)  # raises before the first byte
        rows = _write(cursor, f"SELECT * FROM {REDACTED} ORDER BY time, seq", path)
    report = {
        "heartline_version": __version__,
        "redacted": True,
        "kind": "heartbeats",
        "format": path.suffix[1:],
        "rows": rows,
        "subject": written,
        "salt_id": salt_id(redaction.salt),
        "options": {
            "subject_label": redaction.subject_label,
            "branch_allow_list": sorted(redaction.branches),
            "times": redaction.time_report,
        },
        "dropped": list(DROPPED),
        "columns": columns,
        "scan": scan.summary(),
    }
    write_report(report_path, report)
    return Exported(written, path, report_path, rows, True)


def report_path_of(path: Path) -> Path:
    """Where the report of an export to `path` goes: `out.parquet.report.json`."""
    return path.with_name(path.name + REPORT_SUFFIX)


def write_report(path: Path, report: dict) -> None:
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def check_report_free(path: Path, overwrite: bool) -> None:
    """Raises ValueError when the report of an export to `path` exists and may not be replaced."""
    report_path = report_path_of(path)
    if report_path.exists() and not overwrite:
        raise ValueError(f"{report_path} exists; pass --overwrite to replace it")


def _check_destination(path: Path, overwrite: bool) -> Path:
    """The report's path, after the checks that need no database."""
    if path.suffix not in FORMATS:
        raise ValueError(f"{path.name} must end in .parquet or .json")
    if not path.parent.is_dir():
        raise ValueError(f"no directory {path.parent} to write {path.name} in")
    if path.exists() and not overwrite:
        raise ValueError(f"{path} exists; pass --overwrite to replace it")
    check_report_free(path, overwrite)
    return report_path_of(path)


def _export_raw(
    con: duckdb.DuckDBPyConnection, subject: str, path: Path, report_path: Path
) -> Exported:
    query = f"SELECT * FROM heartbeats WHERE subject = {_literal(subject)} ORDER BY time, seq"
    with closing(con.cursor()) as cursor:
        rows = _write(cursor, query, path)
    report = {
        "heartline_version": __version__,
        "redacted": False,
        "kind": "heartbeats",
        "format": path.suffix[1:],
        "rows": rows,
        "subject": subject,
    }
    write_report(report_path, report)
    return Exported(subject, path, report_path, rows, False)


class RedactedRows(NamedTuple):
    """The query that treats a subject's rows, in two halves so that it can be both stored and
    counted: `columns` maps each exported column to its SQL expression and `source` is the `FROM`
    and `WHERE` they read, with `h` as the stored heartbeat."""

    columns: dict[str, str]
    source: str

    @property
    def select(self) -> str:
        return ", ".join(f"{expression} AS {column}" for column, expression in self.columns.items())


def _redaction_query(
    cursor: duckdb.DuckDBPyConnection,
    subject: str,
    pseudonymizer: Pseudonymizer,
    written_subject: str,
    redaction: Redaction,
) -> RedactedRows:
    """Load the mapping tables (`hl_map_*`, one pseudonym for each distinct stored value) and
    return the query that applies them to the subject's rows."""
    where = f"subject = {_literal(subject)}"
    map_values(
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
        map_values(cursor, column, keys_sql, _whole(pseudonymizer, field))
    map_values(
        cursor,
        "user_agent",
        f"SELECT DISTINCT user_agent FROM heartbeats WHERE {where} AND user_agent IS NOT NULL",
        pseudonymizer.user_agent,
    )
    map_values(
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
    expressions |= {column: redaction.time_sql(f"h.{column}") for column in TIME_COLUMNS}
    columns = {
        column: expressions.get(column, f"h.{column}")
        for column, treatment in TREATMENTS.items()
        if treatment != "dropped"
    }
    joins = " ".join(
        f"LEFT JOIN hl_map_{column} ON h.{column} = hl_map_{column}.k1"
        for column in (*WHOLE_VALUE_FIELDS, "user_agent")
    )
    entity_join = "LEFT JOIN hl_map_entity ON h.entity = hl_map_entity.k1"
    entity_join += " AND h.type IS NOT DISTINCT FROM hl_map_entity.k2"
    dependencies = "SELECT map(list(k1), list(v)) AS mapping FROM hl_map_dependency"
    source = (
        f"FROM heartbeats h {entity_join} {joins} "
        f"CROSS JOIN ({dependencies}) hl_dependencies WHERE h.{where}"
    )
    return RedactedRows(columns, source)


def _redact(cursor: duckdb.DuckDBPyConnection, rows: RedactedRows, redaction: Redaction) -> None:
    """`REDACTED`, a temporary table of the subject's rows with each column treated."""
    cursor.execute(f"CREATE TEMP TABLE {REDACTED} AS SELECT {rows.select} {rows.source}")
    if redaction.shift_weeks:
        check_times_in_band(cursor, REDACTED, TIME_COLUMNS, redaction)


def check_times_in_band(
    cursor: duckdb.DuckDBPyConnection,
    relation: str,
    columns: tuple[str, ...],
    redaction: Redaction,
) -> None:
    """Refuse a shift that takes a time in `columns` of `relation` out of the band heartline reads
    (`model.time`), so that the file still reads back as heartbeats. Says how many rows, never
    which."""
    outside = " OR ".join(f"{c} < {EPOCH_MIN} OR {c} >= {EPOCH_MAX}" for c in columns)
    ((count,),) = cursor.execute(f"SELECT count(*) FROM {relation} WHERE {outside}").fetchall()
    if count:
        raise ValueError(
            f"--shift-weeks {redaction.shift_weeks} moves {count} heartbeats outside the times "
            f"heartline reads (epoch seconds from {EPOCH_MIN} up to {EPOCH_MAX})"
        )


def scan_redacted(
    cursor: duckdb.DuckDBPyConnection, relation: str, subject: str, redaction: Redaction
) -> Scan:
    """The leak scan of the redacted table `relation` (privacy/scan.py). Raises LeakFound, which
    names the columns and kinds and no value, so that nothing is written. What the redaction keeps
    on purpose (the branch allow-list, the placeholder, a caller's label) is no leak."""
    kept = {*redaction.branches, LAST_PROJECT}
    if redaction.subject_label is not None:
        kept.add(redaction.subject_label)
    names = stored_names(cursor, subject, kept, kept_words(cursor, relation))
    result = scan_relation(cursor, relation, {**names, **computer_names()})
    if not result.clean:
        raise LeakFound(result.hits)
    return result


def _whole(pseudonymizer: Pseudonymizer, field: str) -> Callable[[str], str | None]:
    return lambda value: pseudonymizer.whole(field, value)


def _treatments(redaction: Redaction) -> dict[str, str]:
    """`TREATMENTS`, with the two time columns as the options leave them."""
    return TREATMENTS | dict.fromkeys(TIME_COLUMNS, redaction.time_treatment)


def _column_report(
    cursor: duckdb.DuckDBPyConnection, treatments: dict[str, str], rows: RedactedRows
) -> dict[str, dict]:
    """For each exported column: its treatment, how many rows have a value, how many distinct
    values, and how many differ from what is stored (what the treatment changed). Counted over the
    query that makes the rows, in one pass: the stored table and the redacted one are never
    joined (10 million rows against 10 million took 49 s and 2 GB more than the pass itself)."""
    columns = [column for column, treatment in treatments.items() if treatment != "dropped"]
    aggregates = []
    for column in columns:
        redacted = rows.columns[column]
        aggregates += [f"count({redacted})", f"count(DISTINCT {redacted})"]
        changed = f"count(*) FILTER (WHERE {redacted} IS DISTINCT FROM h.{column})"
        aggregates.append("0" if treatments[column] == "kept" else changed)
    (row,) = cursor.execute(f"SELECT {', '.join(aggregates)} {rows.source}").fetchall()
    return {
        column: dict(
            zip(
                ("treatment", "values", "distinct", "changed"),
                (treatments[column], *row[3 * n : 3 * n + 3]),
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
