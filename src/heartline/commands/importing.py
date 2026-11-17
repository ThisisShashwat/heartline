"""`heartline import FILE...`: read exports, dumps, listings and CLI JSON into the store."""

from contextlib import closing
from pathlib import Path
from typing import Annotated, NamedTuple

import duckdb
import typer

from heartline.commands.options import DEFAULT_DB, DbOption
from heartline.commands.render import console, fail, plain, span, table
from heartline.ingest.formats.wakatime_dump import UserAgentFileError, load_user_agents
from heartline.ingest.runner import IMPORT_ERRORS, READERS, ImportSummary, import_file
from heartline.store.connect import connect
from heartline.store.migrate import SchemaTooNew, migrate

FORMATS = ", ".join(sorted(READERS))


class Outcome(NamedTuple):
    path: Path
    summary: ImportSummary | None
    error: str | None


def import_files(
    files: Annotated[
        list[Path], typer.Argument(exists=True, dir_okay=False, help="Files to import.")
    ],
    subject: Annotated[
        str, typer.Option(help="Whose heartbeats these are, a local label.")
    ] = "default",
    format: Annotated[
        str | None, typer.Option(help=f"One of {FORMATS}. Detected from the file when left out.")
    ] = None,
    allow_overlap: Annotated[
        bool,
        typer.Option(help="Import even if rows of another format already cover the time range."),
    ] = False,
    user_agents: Annotated[
        Path | None,
        typer.Option(
            exists=True, dir_okay=False, help="Saved user_agents response, for wakatime-dump."
        ),
    ] = None,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Read each FILE into the database and show what happened to every row.

    The file may be zipped or gzipped. Rows that cannot be read are kept as rejects, see
    `heartline inspect rejects`. Exits with an error if a file failed or every row of it was
    rejected.
    """
    agents = _load_user_agents(user_agents)
    with closing(connect(db)) as con:
        _migrate(con, db)
        outcomes = [
            _import_one(con, path, subject, format, allow_overlap, agents) for path in files
        ]
    _show(outcomes)
    if any(outcome.error for outcome in outcomes):
        raise typer.Exit(1)


def _load_user_agents(path: Path | None):
    if path is None:
        return None
    try:
        return load_user_agents(path)
    except UserAgentFileError as error:
        fail(f"{path}: {error}")


def _migrate(con: duckdb.DuckDBPyConnection, db: Path) -> None:
    try:
        migrate(con)
    except SchemaTooNew as error:
        fail(f"{db}: {error}. Upgrade heartline.")


def _import_one(con, path: Path, subject: str, format, allow_overlap: bool, agents) -> Outcome:
    try:
        with console().status(f"importing {path.name}"):
            summary = import_file(con, path, subject, format, allow_overlap, agents)
    except IMPORT_ERRORS as error:
        return Outcome(path, None, str(error))
    if summary.rows_read and summary.rejected == summary.rows_read:
        hint = f"see `heartline inspect rejects --import-id {summary.import_id}`"
        return Outcome(
            path, summary, f"every one of the {summary.rows_read} rows was rejected, {hint}"
        )
    return Outcome(path, summary, None)


def _show(outcomes: list[Outcome]) -> None:
    done = [outcome for outcome in outcomes if outcome.summary]
    if done:
        listing = table(
            "Imported",
            "file",
            "format",
            "read",
            "inserted",
            "duplicate",
            "rejected",
            "time range (UTC)",
        )
        for path, summary, _ in done:
            listing.add_row(
                plain(path.name),
                summary.source_format,
                str(summary.rows_read),
                str(summary.inserted),
                str(summary.duplicate),
                str(summary.rejected),
                span(*summary.time_range) if summary.time_range else "",
            )
        console().print(listing)
    errors = console(stderr=True)
    for path, summary, error in outcomes:
        for warning in summary.warnings if summary else []:
            errors.print(plain(f"warning: {path.name}: {warning}"), style="yellow")
        if error:
            errors.print(plain(f"error: {path.name}: {error}"), style="red")
