from dataclasses import asdict

import typer

from heartline.commands import outputs
from heartline.commands.group import make_app
from heartline.commands.opening import open_connection
from heartline.commands.options import DEFAULT_DB, DbOption, JsonOption
from heartline.commands.render import emit_json, fail, plain
from heartline.store.info import database_info
from heartline.store.migrate import SchemaTooNew, current_version, has_schema_version, migrate

SUBJECTS_NAMED = 10  # the subjects `info` names before it says "and N more"

app = make_app(help="Create and inspect the heartline database.", no_args_is_help=True)


@app.command()
def init(db: DbOption = DEFAULT_DB) -> None:
    """Create the database if it is missing and apply any pending migrations."""
    with open_connection(db) as con:
        try:
            applied = migrate(con)
        except SchemaTooNew as error:
            fail(f"{db}: {error}. Upgrade heartline.")
        version = current_version(con)
    if applied:
        typer.echo(f"{db}: applied migrations {applied}, schema version {version}")
    else:
        typer.echo(f"{db}: already up to date, schema version {version}")


@app.command()
def info(as_json: JsonOption = False, db: DbOption = DEFAULT_DB) -> None:
    """Show the DuckDB and schema versions and the row count of each table."""
    if not db.exists():
        fail(f"no database at {db}. Run `heartline db init` first.")
    with open_connection(db, read_only=True) as con:
        if not has_schema_version(con):
            fail(f"{db} is not a heartline database. Run `heartline db init` on a new file.")
        report = database_info(con)
    if as_json:
        emit_json(outputs.DatabaseInfo, {"database": db, **asdict(report)})
        return
    rows = [
        ("database", db),
        ("duckdb", report.duckdb_version),
        ("storage version", report.storage_version),
        ("schema version", report.schema_version),
        *report.row_counts.items(),
        ("subjects", _subjects(report.subjects)),
    ]
    for label, value in rows:
        typer.echo(plain(f"{label + ':':<17}{value}").plain)


def _subjects(names: list[str]) -> str:
    """How many subjects there are and, for a few, which: the question after several imports."""
    if not names:
        return "0"
    more = len(names) - SUBJECTS_NAMED
    listed = ", ".join(names[:SUBJECTS_NAMED]) + (f" and {more} more" if more > 0 else "")
    return f"{len(names)}: {listed}"
