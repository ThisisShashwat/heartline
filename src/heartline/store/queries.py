"""Read-only questions about what is stored, for `heartline inspect` (T013) and the web API (T046).

Plain data in, plain data out: the commands decide how it looks. A `subject` of None means every
subject. Column names that go into SQL text come from constants here, never from the caller.
"""

from typing import NamedTuple

import duckdb

GROUPED_COLUMNS = ("category", "type", "source_format", "editor")
HEAD_COLUMNS = ("time", "category", "type", "entity", "project", "editor", "source_format")


class Stats(NamedTuple):
    rows: int
    first: float | None  # earliest and latest `time`, None when there are no rows
    last: float | None
    counts: dict[str, list[tuple[str | None, int]]]  # per grouped column, most common first


class SubjectRows(NamedTuple):
    subject: str
    rows: int
    first: float  # earliest and latest `time`
    last: float


class Intake(NamedTuple):
    imports: int  # import runs, including ones that kept no heartbeat
    rejects: int  # rows those imports could not read


class Reject(NamedTuple):
    import_id: int
    row_index: int
    error: str
    raw: str | None


def stats(con: duckdb.DuckDBPyConnection, subject: str | None = None) -> Stats:
    where, parameters = _subject_filter(subject)
    rows, first, last = con.execute(
        f"SELECT count(*), min(time), max(time) FROM heartbeats {where}", parameters
    ).fetchone()
    counts = {column: _count_by(con, column, where, parameters) for column in GROUPED_COLUMNS}
    return Stats(rows, first, last, counts)


def stats_dict(result: Stats) -> dict:
    """The JSON of `heartline inspect stats --json`."""
    return {
        "rows": result.rows,
        "first": result.first,
        "last": result.last,
        "counts": {
            column: [{"value": value, "rows": rows} for value, rows in counts]
            for column, counts in result.counts.items()
        },
    }


def head(
    con: duckdb.DuckDBPyConnection, subject: str | None = None, limit: int = 10
) -> list[tuple]:
    """The first `limit` heartbeats in time order, as `HEAD_COLUMNS`."""
    where, parameters = _subject_filter(subject)
    return con.execute(
        f"SELECT {', '.join(HEAD_COLUMNS)} FROM heartbeats {where} ORDER BY time, seq LIMIT ?",
        [*parameters, limit],
    ).fetchall()


def rejects(
    con: duckdb.DuckDBPyConnection, import_id: int | None = None, limit: int = 20
) -> list[Reject]:
    where, parameters = ("", []) if import_id is None else ("WHERE import_id = ?", [import_id])
    rows = con.execute(
        "SELECT import_id, row_index, error, raw FROM rejects "
        f"{where} ORDER BY import_id, row_index LIMIT ?",
        [*parameters, limit],
    ).fetchall()
    return [Reject(*row) for row in rows]


def subjects(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Every subject that has heartbeats, in name order."""
    rows = con.execute("SELECT DISTINCT subject FROM heartbeats ORDER BY subject").fetchall()
    return [subject for (subject,) in rows]


def resolve_subject(con: duckdb.DuckDBPyConnection, subject: str | None) -> str:
    """The subject asked for, or the only one stored. Engines need one subject's heartbeats, and so
    does an export. Raises ValueError, saying what is stored, when it cannot say which."""
    found = subjects(con)
    if subject is None:
        if len(found) == 1:
            return found[0]
        detail = "no heartbeats are stored" if not found else f"found {', '.join(found)}"
        raise ValueError(f"pass --subject: {detail}")
    if subject not in found:
        raise ValueError(f"no heartbeats for subject {subject!r} (found: {', '.join(found)})")
    return subject


def subject_rows(con: duckdb.DuckDBPyConnection) -> list[SubjectRows]:
    """Every subject that has heartbeats, with its row count and time range, in name order."""
    rows = con.execute(
        "SELECT subject, count(*), min(time), max(time) FROM heartbeats "
        "GROUP BY subject ORDER BY subject"
    ).fetchall()
    return [SubjectRows(*row) for row in rows]


def intake(con: duckdb.DuckDBPyConnection, subject: str | None = None) -> Intake:
    """How many imports a subject has and how many rows they rejected."""
    where, parameters = _subject_filter(subject)
    return Intake(
        *con.execute(
            f"SELECT (SELECT count(*) FROM imports {where}), "
            f"(SELECT count(*) FROM rejects WHERE import_id IN (SELECT id FROM imports {where}))",
            parameters * 2,
        ).fetchone()
    )


def _subject_filter(subject: str | None) -> tuple[str, list]:
    return ("", []) if subject is None else ("WHERE subject = ?", [subject])


def _count_by(
    con: duckdb.DuckDBPyConnection, column: str, where: str, parameters: list
) -> list[tuple[str | None, int]]:
    return con.execute(
        f"SELECT {column}, count(*) AS n FROM heartbeats {where} GROUP BY {column} "
        f"ORDER BY n DESC, {column} NULLS LAST",
        parameters,
    ).fetchall()
