"""Copy rows of one subject into a subject of its own (backlog T097a, T110).

A reviewer asks about one project ("this project claims 40 hours"), and the engines, sessions,
flags and the report all work on a subject, so the project becomes one. A comparison asks about
rows picked by any condition (the rest of an account, split by the tool that sent it), and
`copy_rows` makes a subject of those. The copy is a subject like any other: `cohort` counts it
beside the one it came from, which is the cost of not giving every engine a project option
(docs/cli.md "One project at a time").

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
# Parameter names the copy statement binds itself, so a condition cannot use them.
RESERVED = ("source", "subject", "import_id", "time_low", "time_high")


class Copied(NamedTuple):
    import_id: int
    read: int  # rows of the source that satisfy the condition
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
    meta = {"copied_from": {"subject": source, "project": project}}
    what = f"of project {project!r}"
    return copy_rows(con, source, target, "project = $project", {"project": project}, meta, what)


def copy_rows(
    con: duckdb.DuckDBPyConnection,
    source: str,
    target: str,
    where: str,
    parameters: dict[str, object],
    meta: dict,
    what: str | None = None,
) -> Copied:
    """Add the heartbeats of subject `source` that satisfy `where` to subject `target`.

    `where` is SQL over the columns of `heartbeats`, with its values as named parameters (`$name`)
    taken from `parameters`. It is pasted into the statement, so it is written in code and never
    comes from a user. `meta` is stored in the new `imports` row. `what` finishes the error for a
    condition that matches nothing (`subject 'x' has no heartbeats <what>`), the condition itself
    when None.

    Raises ValueError when the two subjects are the same, a parameter has a name the statement
    uses itself (`RESERVED`) or the source has no heartbeat that satisfies `where`. The copy is one
    transaction, so an error leaves neither rows nor an `imports` row. Call it outside any other
    transaction.
    """
    if source == target:
        raise ValueError(f"the source and the target are both {source!r}: pick another target")
    clash = [name for name in RESERVED if name in parameters]
    if clash:
        raise ValueError(f"the parameters {clash} are used by the copy itself: rename them")
    read, first, last = _matching_rows(con, source, where, parameters)
    if not read:
        raise ValueError(f"subject {source!r} has no heartbeats {what or f'where {where}'}")
    con.begin()
    try:
        import_id = create_import(con, target, SOURCE_FORMAT)
        inserted = _insert(con, import_id, source, target, where, parameters, (first, last))
        finish_import(con, import_id, inserted, read - inserted, 0, meta)
        con.commit()
    except Exception:
        con.rollback()
        raise
    return Copied(import_id, read, inserted, read - inserted, first, last)


def _matching_rows(
    con: duckdb.DuckDBPyConnection, source: str, where: str, parameters: dict[str, object]
) -> tuple[int, float | None, float | None]:
    sql = (
        "SELECT count(*), min(time), max(time) FROM heartbeats "
        f"WHERE subject = $source AND ({where})"
    )
    return con.execute(sql, {**parameters, "source": source}).fetchone()


def _insert(
    con: duckdb.DuckDBPyConnection,
    import_id: int,
    source: str,
    target: str,
    where: str,
    parameters: dict[str, object],
    span: tuple[float, float],
) -> int:
    template = files("heartline.store").joinpath("sql/copy_project.sql").read_text(encoding="utf-8")
    columns, row_key = ", ".join(MODEL_COLUMNS), row_key_sql("$subject")
    sql = template.format(columns=columns, row_key=row_key, where=where)
    bound = {**parameters, "source": source, "subject": target, "import_id": import_id}
    bound |= {"time_low": span[0], "time_high": span[1]}
    return con.execute(sql, bound).fetchone()[0]
