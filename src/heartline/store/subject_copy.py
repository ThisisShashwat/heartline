"""Copy one project of a subject into a subject of its own (backlog T097a).

A reviewer asks about one project ("this project claims 40 hours"), and the engines, sessions,
flags and the report all work on a subject, so the project becomes one. The copy is a subject like
any other: `cohort` counts it beside the one it came from, which is the cost of not giving every
engine a project option (docs/cli.md "One project at a time").

The rows keep every column but the three the store hands out: a new `seq` in the source's order,
the key they have in the target subject, and the `import_id` of an `imports` row that says where
they came from. A row the target already has is not added again, as in an import.
"""

from importlib.resources import files
from typing import NamedTuple

import duckdb

from heartline.store.imports import create_import, finish_import
from heartline.store.insert import MODEL_COLUMNS, row_key_sql

SOURCE_FORMAT = "subject-copy"


class Copied(NamedTuple):
    import_id: int
    read: int  # rows of the project in the source
    inserted: int
    duplicate: int  # rows the target had already
    first: float  # earliest and latest `time` among the rows read
    last: float


def copy_project(con: duckdb.DuckDBPyConnection, source: str, target: str, project: str) -> Copied:
    """Add the heartbeats of `project` in subject `source` to subject `target`.

    Raises ValueError when the two subjects are the same or the source has no heartbeat of the
    project (a project name is matched exactly, case included). The copy is one transaction, so
    an error leaves neither rows nor an `imports` row. Call it outside any other transaction.
    """
    if source == target:
        raise ValueError(f"the source and the target are both {source!r}: pick another target")
    read, first, last = _project_rows(con, source, project)
    if not read:
        raise ValueError(f"subject {source!r} has no heartbeats of project {project!r}")
    con.begin()
    try:
        import_id = create_import(con, target, SOURCE_FORMAT)
        inserted = _insert(con, import_id, source, target, project, (first, last))
        meta = {"copied_from": {"subject": source, "project": project}}
        finish_import(con, import_id, inserted, read - inserted, 0, meta)
        con.commit()
    except Exception:
        con.rollback()
        raise
    return Copied(import_id, read, inserted, read - inserted, first, last)


def _project_rows(
    con: duckdb.DuckDBPyConnection, source: str, project: str
) -> tuple[int, float | None, float | None]:
    return con.execute(
        "SELECT count(*), min(time), max(time) FROM heartbeats WHERE subject = ? AND project = ?",
        [source, project],
    ).fetchone()


def _insert(
    con: duckdb.DuckDBPyConnection,
    import_id: int,
    source: str,
    target: str,
    project: str,
    span: tuple[float, float],
) -> int:
    template = files("heartline.store").joinpath("sql/copy_project.sql").read_text(encoding="utf-8")
    sql = template.format(columns=", ".join(MODEL_COLUMNS), row_key=row_key_sql("$subject"))
    parameters = {"source": source, "subject": target, "project": project, "import_id": import_id}
    parameters |= {"time_low": span[0], "time_high": span[1]}
    return con.execute(sql, parameters).fetchone()[0]
