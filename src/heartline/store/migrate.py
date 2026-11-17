"""Apply the numbered SQL files in `migrations/` once each, oldest first.

`schema_version` is this module's own bookkeeping, so it is created here and not in a migration.
Each migration and its `schema_version` row commit together, so a failed one leaves nothing behind.
"""

import re
from importlib.resources import files
from typing import NamedTuple

import duckdb

_FILE_NAME = re.compile(r"(\d{4})_[a-z0-9_]+\.sql")


class Migration(NamedTuple):
    version: int
    name: str
    sql: str


class SchemaTooNew(RuntimeError):
    """The database was migrated by a newer heartline than this one."""


def migrate(con: duckdb.DuckDBPyConnection) -> list[int]:
    """Apply every migration the database has not recorded. Returns the versions applied now."""
    con.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        "version INTEGER PRIMARY KEY, name VARCHAR NOT NULL, "
        "applied_at TIMESTAMP NOT NULL DEFAULT (current_timestamp AT TIME ZONE 'UTC'))"
    )
    known = load_migrations()
    applied = applied_versions(con)
    if newer := applied - {migration.version for migration in known}:
        raise SchemaTooNew(f"database has migrations this heartline lacks: {sorted(newer)}")
    pending = [migration for migration in known if migration.version not in applied]
    for migration in pending:
        _apply(con, migration)
    return [migration.version for migration in pending]


def load_migrations() -> list[Migration]:
    migrations = [_read(path) for path in files("heartline.store").joinpath("migrations").iterdir()]
    migrations.sort()
    versions = [migration.version for migration in migrations]
    if len(set(versions)) != len(versions):
        raise ValueError(f"two migration files share a version number: {versions}")
    return migrations


def has_schema_version(con: duckdb.DuckDBPyConnection) -> bool:
    found = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = 'schema_version'"
    ).fetchone()
    return found[0] == 1


def applied_versions(con: duckdb.DuckDBPyConnection) -> set[int]:
    return {version for (version,) in con.execute("SELECT version FROM schema_version").fetchall()}


def current_version(con: duckdb.DuckDBPyConnection) -> int:
    return con.execute("SELECT coalesce(max(version), 0) FROM schema_version").fetchone()[0]


def _read(path) -> Migration:
    match = _FILE_NAME.fullmatch(path.name)
    if match is None:
        raise ValueError(f"migration file name must look like 0001_name.sql, got {path.name!r}")
    return Migration(int(match.group(1)), path.name, path.read_text(encoding="utf-8"))


def _apply(con: duckdb.DuckDBPyConnection, migration: Migration) -> None:
    con.begin()
    try:
        con.execute(migration.sql)
        con.execute(
            "INSERT INTO schema_version (version, name) VALUES (?, ?)",
            [migration.version, migration.name],
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
