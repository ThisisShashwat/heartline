from contextlib import closing
from typing import NoReturn

import typer

from heartline.commands.options import DEFAULT_DB, DbOption
from heartline.store.connect import connect
from heartline.store.info import database_info
from heartline.store.migrate import SchemaTooNew, current_version, has_schema_version, migrate

app = typer.Typer(help="Create and inspect the heartline database.", no_args_is_help=True)


@app.command()
def init(db: DbOption = DEFAULT_DB) -> None:
    """Create the database if it is missing and apply any pending migrations."""
    with closing(connect(db)) as con:
        try:
            applied = migrate(con)
        except SchemaTooNew as error:
            _fail(f"{db}: {error}. Upgrade heartline.")
        version = current_version(con)
    if applied:
        typer.echo(f"{db}: applied migrations {applied}, schema version {version}")
    else:
        typer.echo(f"{db}: already up to date, schema version {version}")


@app.command()
def info(db: DbOption = DEFAULT_DB) -> None:
    """Show the DuckDB and schema versions and the row count of each table."""
    if not db.exists():
        _fail(f"no database at {db}. Run `heartline db init` first.")
    with closing(connect(db, read_only=True)) as con:
        if not has_schema_version(con):
            _fail(f"{db} is not a heartline database. Run `heartline db init` on a new file.")
        report = database_info(con)
    rows = [
        ("database", db),
        ("duckdb", report.duckdb_version),
        ("storage version", report.storage_version),
        ("schema version", report.schema_version),
        *report.row_counts.items(),
    ]
    for label, value in rows:
        typer.echo(f"{label + ':':<17}{value}")


def _fail(message: str) -> NoReturn:
    typer.echo(f"error: {message}", err=True)
    raise typer.Exit(1)
