from pathlib import Path

import duckdb


def connect(path: str | Path, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open the DuckDB file at `path`. A writer creates the file if it is missing."""
    return duckdb.connect(str(path), read_only=read_only)
