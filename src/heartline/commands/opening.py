"""Open the database for the commands that only read it."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

import duckdb

from heartline.commands.render import fail
from heartline.store.connect import connect
from heartline.store.migrate import SchemaTooNew, has_schema_version, migrate


@contextmanager
def open_writable(db: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """A connection to `db`, created when it does not exist, with its schema brought up to date."""
    with closing(connect(db)) as con:
        try:
            migrate(con)
        except SchemaTooNew as error:
            fail(f"{db}: {error}. Upgrade heartline.")
        yield con


@contextmanager
def open_readonly(db: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """A read-only connection, or a clear error for a missing or foreign file."""
    if not db.exists():
        fail(f"no database at {db}. Run `heartline import` first.")
    with closing(connect(db, read_only=True)) as con:
        if not has_schema_version(con):
            fail(f"{db} is not a heartline database.")
        yield con
