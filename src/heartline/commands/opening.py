"""Open the database for the commands that only read it."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

import duckdb

from heartline.commands.render import fail
from heartline.store.connect import connect
from heartline.store.migrate import has_schema_version


@contextmanager
def open_readonly(db: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """A read-only connection, or a clear error for a missing or foreign file."""
    if not db.exists():
        fail(f"no database at {db}. Run `heartline import` first.")
    with closing(connect(db, read_only=True)) as con:
        if not has_schema_version(con):
            fail(f"{db} is not a heartline database.")
        yield con
