"""Bookkeeping for one import: the `imports` row and the `rejects` rows."""

import hashlib
import json
from pathlib import Path

import duckdb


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
            None if meta is None else json.dumps(meta),
            import_id,
        ],
    )


def record_reject(
    con: duckdb.DuckDBPyConnection, import_id: int, row_index: int, error: str, raw: object
) -> None:
    """Keep a row that failed validation, with the reason and the row as the source had it."""
    con.execute(
        "INSERT INTO rejects (import_id, row_index, error, raw) VALUES (?, ?, ?, ?)",
        [import_id, row_index, error, json.dumps(raw, default=str)],
    )


def sha256_of_file(path: str | Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
