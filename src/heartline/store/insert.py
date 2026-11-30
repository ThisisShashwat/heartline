"""Insert heartbeats, skipping those the subject already has (architecture.md section 3, rule 5).

A batch is serialised to JSON, staged in a temp table and loaded in one transaction. JSON through
`json_transform_strict` stages about 70,000 rows a second with no extra dependency. Measured on this
machine, `executemany` managed about 200 and column-wise list parameters about 19,000.
"""

import json
from collections.abc import Iterable
from importlib.resources import files
from typing import NamedTuple

import duckdb

from heartline.model.heartbeat import Heartbeat

MODEL_COLUMNS = tuple(Heartbeat.model_fields)

# The fields that make two heartbeats the same one, after `subject`. Rule 5 in architecture.md.
KEY_COLUMNS = (
    "time",
    "entity",
    "type",
    "category",
    "project",
    "branch",
    "language",
    "editor",
    "operating_system",
    "machine",
    "user_agent",
    "is_write",
    "lineno",
    "lines",
    "cursorpos",
    "line_additions",
    "line_deletions",
    "project_root_count",
    "dependencies",
    "ai_model",
    "ai_session",
    "ai_subscription_plan",
    "ai_input_tokens",
    "ai_output_tokens",
    "ai_cached_input_tokens",
    "ai_prompt_length",
    "ai_line_changes",
    "human_line_changes",
)

LIST_SEPARATOR = "chr(30)"


class BatchResult(NamedTuple):
    inserted: int
    duplicate: int


def insert_batch(
    con: duckdb.DuckDBPyConnection, import_id: int, subject: str, rows: Iterable[Heartbeat]
) -> BatchResult:
    """Insert the rows the subject does not have, return how many went in and how many did not.

    The batch is one transaction of its own, so call this outside any other transaction.
    """
    documents = [row.model_dump_json() for row in rows]
    if not documents:
        return BatchResult(0, 0)
    con.begin()
    try:
        _stage(con, documents)
        inserted = _insert_new(con, import_id, subject)
        con.execute("DROP TABLE batch_stage")
        con.commit()
    except Exception:
        con.rollback()
        raise
    return BatchResult(inserted, len(documents) - inserted)


def _stage(con: duckdb.DuckDBPyConnection, documents: list[str]) -> None:
    """Load the batch with `seq` taken from the sequence in file order.

    The strict variant raises on a value of the wrong type. The lenient one turns it into NULL.
    """
    con.execute(
        "CREATE TEMP TABLE batch_stage AS "
        "SELECT nextval('seq') AS seq, unnest(json_transform_strict(document, $structure::JSON)) "
        "FROM (SELECT unnest($documents::VARCHAR[]) AS document)",
        {"structure": _structure(con), "documents": documents},
    )


def _structure(con: duckdb.DuckDBPyConnection) -> str:
    """The column types of the model's fields, read from the table so there is one source."""
    types = dict(
        con.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = 'heartbeats'"
        ).fetchall()
    )
    return json.dumps({column: types[column] for column in MODEL_COLUMNS})


def _insert_sql() -> str:
    template = files("heartline.store").joinpath("sql/insert_new.sql").read_text(encoding="utf-8")
    return template.format(columns=", ".join(MODEL_COLUMNS), row_key=row_key_sql("$subject"))


def row_key_sql(subject: str) -> str:
    """The SQL of a row's dedupe key, for a row of the subject that the SQL text `subject` gives.

    It reads the row's columns by name, so it goes in a SELECT over rows that have them. The one
    place that says what the key is: the importer's insert and `subject_copy` both build it here.
    """
    parts = ", ".join(_key_part(column) for column in KEY_COLUMNS)
    return (
        f"dedupe_key(list_concat([CAST({subject} AS VARCHAR), {parts}], "
        "CASE WHEN source_row_id IS NULL THEN CAST([] AS VARCHAR[]) ELSE [source_row_id] END))"
    )


def _insert_new(con: duckdb.DuckDBPyConnection, import_id: int, subject: str) -> int:
    """Insert the staged rows the subject lacks. The batch's time range prunes the stored side."""
    time_low, time_high = con.execute("SELECT min(time), max(time) FROM batch_stage").fetchone()
    parameters = {"subject": subject, "import_id": import_id}
    parameters |= {"time_low": time_low, "time_high": time_high}
    return con.execute(_insert_sql(), parameters).fetchone()[0]


def _key_part(column: str) -> str:
    if column == "dependencies":
        return f"array_to_string({column}, {LIST_SEPARATOR})"
    return f"CAST({column} AS VARCHAR)"
