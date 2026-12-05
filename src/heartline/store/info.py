from dataclasses import dataclass

import duckdb

from heartline.store.migrate import current_version
from heartline.store.queries import subjects

COUNTED_TABLES = ("heartbeats", "imports", "rejects")


@dataclass(frozen=True)
class DatabaseInfo:
    duckdb_version: str
    storage_version: str
    schema_version: int
    row_counts: dict[str, int]
    subjects: list[str]  # every subject that has heartbeats, in name order


def database_info(con: duckdb.DuckDBPyConnection) -> DatabaseInfo:
    return DatabaseInfo(
        duckdb_version=duckdb.__version__,
        storage_version=_storage_version(con),
        schema_version=current_version(con),
        row_counts={table: _row_count(con, table) for table in COUNTED_TABLES},
        subjects=subjects(con),
    )


def _storage_version(con: duckdb.DuckDBPyConnection) -> str:
    """The format label DuckDB reports for the open file, such as 'v2.0.0+'."""
    return con.execute(
        "SELECT tags['storage_version'] FROM duckdb_databases() "
        "WHERE database_name = current_database()"
    ).fetchone()[0]


def _row_count(con: duckdb.DuckDBPyConnection, table: str) -> int:
    return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
