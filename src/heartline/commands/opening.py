"""Open the database for the commands, turning what a user can get wrong into an error line."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

import duckdb

from heartline.commands.render import fail
from heartline.store.connect import connect
from heartline.store.migrate import SchemaTooNew, has_schema_version, migrate


@contextmanager
def open_connection(db: Path, read_only: bool = False) -> Iterator[duckdb.DuckDBPyConnection]:
    """A connection to `db`. A file that is not DuckDB, a folder, a path that cannot be written or
    a database another process has open is an error line, not a traceback."""
    if not db.parent.exists():
        fail(f"cannot open {db}: its folder does not exist, create it first")
    try:
        con = connect(db, read_only=read_only)
    except duckdb.IOException as error:
        fail(f"cannot open {db}: {_why(error)}")
    with closing(con):
        yield con


@contextmanager
def open_writable(db: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """A connection to `db`, created when it does not exist, with its schema brought up to date."""
    with open_connection(db) as con:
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
    with open_connection(db, read_only=True) as con:
        if not has_schema_version(con):
            fail(f"{db} is not a heartline database.")
        yield con


# What DuckDB says when another process holds the file: Windows' own words, and the message of
# the lock it could not take on Linux and macOS.
_HELD = ("being used by another process", "could not set lock")


def _why(error: Exception) -> str:
    """DuckDB's first line and, for a file another process holds, what to do about it, which that
    line does not say: an `import` that is still running locks the file for every command, and
    `heartline serve` keeps it open for reading, which only a command that writes cannot share."""
    line = str(error).strip().splitlines()[0].rstrip(".")
    if not any(words in line.lower() for words in _HELD):
        return line
    return (
        f"{line}. Another process has it open: an import that is still running, or `heartline "
        "serve` when this command writes. Stop it and run the command again"
    )
