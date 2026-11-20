"""Bookkeeping for one import: the `imports` row and the `rejects` rows."""

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

import duckdb

# Stored where a value is nested deeper than Python's JSON encoder goes (a `RecursionError`, which
# only a hostile file reaches), so that the reject or the import is still recorded.
UNSTORABLE = "nested too deeply to keep"


def create_import(
    con: duckdb.DuckDBPyConnection,
    subject: str,
    source_format: str,
    file_name: str | None = None,
    file_sha256: str | None = None,
) -> int:
    """Add an `imports` row with zero counts and return its id, to stamp on the heartbeats."""
    return con.execute(
        "INSERT INTO imports (subject, source_format, file_name, file_sha256) "
        "VALUES (?, ?, ?, ?) RETURNING id",
        [subject, source_format, file_name, file_sha256],
    ).fetchone()[0]


def finish_import(
    con: duckdb.DuckDBPyConnection,
    import_id: int,
    inserted: int,
    duplicate: int,
    rejected: int,
    meta: dict | None = None,
) -> None:
    """Record the final counts. Every row read was inserted, a duplicate or rejected."""
    con.execute(
        "UPDATE imports SET rows_read = ?, rows_inserted = ?, rows_duplicate = ?, "
        "rows_rejected = ?, meta = ? WHERE id = ?",
        [
            inserted + duplicate + rejected,
            inserted,
            duplicate,
            rejected,
            None if meta is None else _meta_text(meta),
            import_id,
        ],
    )


def _meta_text(meta: dict) -> str:
    """The meta as JSON, with each value that cannot be encoded replaced by `UNSTORABLE`."""
    try:
        return json.dumps(meta)
    except RecursionError:
        return json.dumps({key: _storable(value) for key, value in meta.items()})


def _storable(value: object) -> object:
    try:
        json.dumps(value)
    except RecursionError:
        return UNSTORABLE
    return value


def _raw_text(raw: object) -> str:
    """A rejected row as JSON text, or `UNSTORABLE` as JSON when it is nested too deeply."""
    try:
        return json.dumps(raw, default=str)
    except RecursionError:
        return json.dumps(UNSTORABLE)


def record_rejects(
    con: duckdb.DuckDBPyConnection, import_id: int, rejects: Iterable[tuple[int, str, object]]
) -> None:
    """Keep rejected rows, each `(row_index, error, raw)`: the reason and the row as the source
    had it, as JSON. One statement for all of them, since a statement each is too slow for a file
    in which most rows are rejected."""
    rows = list(rejects)
    if not rows:
        return
    con.execute(
        "INSERT INTO rejects (import_id, row_index, error, raw) "
        "SELECT ?, unnest(?::BIGINT[]), unnest(?::VARCHAR[]), unnest(?::JSON[])",
        [
            import_id,
            [index for index, _, _ in rows],
            [error for _, error, _ in rows],
            [_raw_text(raw) for _, _, raw in rows],
        ],
    )


def sha256_of_file(path: str | Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
