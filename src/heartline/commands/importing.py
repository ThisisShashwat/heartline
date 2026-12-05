"""`heartline import FILE...`: read exports, dumps, listings and CLI JSON into the store."""

from pathlib import Path
from typing import Annotated, NamedTuple

import typer

from heartline.commands import outputs
from heartline.commands.opening import open_writable
from heartline.commands.options import DEFAULT_DB, DbOption, JsonOption
from heartline.commands.render import alert, console, emit_json, fail, plain, reason, span, table
from heartline.ingest.formats.wakatime_dump import UserAgentFileError, load_user_agents
from heartline.ingest.runner import IMPORT_ERRORS, READERS, ImportSummary, import_file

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
        typer.Option(
            "--allow-overlap",
            help="Import even if rows of another format already cover the time range.",
        ),
    ] = False,
    user_agents: Annotated[
        Path | None,
        typer.Option(
            exists=True, dir_okay=False, help="Saved user_agents response, for wakatime-dump."
        ),
    ] = None,
    as_json: JsonOption = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Read each FILE into the database and show what happened to every row.

    The file may be zipped or gzipped. Rows that cannot be read are kept as rejects, see
    `heartline inspect rejects`. Exits with an error if a file failed or every row of it was
    rejected. With --json the outcome of each file is on stdout and warnings and errors stay on
    stderr.
    """
    agents = _load_user_agents(user_agents)
    with open_writable(db) as con:
        outcomes = [
            _import_one(con, path, subject, format, allow_overlap, agents) for path in files
        ]
    if as_json:
        files = [_outcome_dict(outcome, subject) for outcome in outcomes]
        emit_json(outputs.Import, files, rows="files")
    else:
        _show_summaries(outcomes, subject)
    _show_problems(outcomes)
    if any(outcome.error for outcome in outcomes):
        raise typer.Exit(1)


def _load_user_agents(path: Path | None):
    if path is None:
        return None
    try:
        return load_user_agents(path)
    except (UserAgentFileError, *IMPORT_ERRORS) as error:
        fail(f"{path}: {reason(error)}")


def _import_one(con, path: Path, subject: str, format, allow_overlap: bool, agents) -> Outcome:
    try:
        with console().status(f"importing {path.name}"):
            summary = import_file(con, path, subject, format, allow_overlap, agents)
    except IMPORT_ERRORS as error:
        return Outcome(path, None, reason(error))
    hint = f"see `heartline inspect rejects --import-id {summary.import_id}`"
    if summary.rows_read and summary.rejected == summary.rows_read:
        return Outcome(
            path, summary, f"every one of the {summary.rows_read} rows was rejected, {hint}"
        )
    if summary.rejected:
        summary.warnings.append(
            f"{summary.rejected} of {summary.rows_read} rows were rejected, {hint}"
        )
    return Outcome(path, summary, None)


def _outcome_dict(outcome: Outcome, subject: str) -> dict:
    summary = outcome.summary
    return {
        "file": str(outcome.path),
        "subject": subject,
        "error": outcome.error,
        "import_id": summary and summary.import_id,
        "format": summary and summary.source_format,
        "read": summary and summary.rows_read,
        "inserted": summary and summary.inserted,
        "duplicate": summary and summary.duplicate,
        "rejected": summary and summary.rejected,
        "time_range": summary and summary.time_range,
        "warnings": summary.warnings if summary else [],
    }


def _show_summaries(outcomes: list[Outcome], subject: str) -> None:
    done = [outcome for outcome in outcomes if outcome.summary]
    if done:
        listing = table(
            "Imported",
            "file",
            "subject",
            "format",
            "read",
            "inserted",
            "duplicate",
            "rejected",
            "time range (UTC)",
            nowrap=("time range (UTC)",),
        )
        for path, summary, _ in done:
            listing.add_row(
                plain(path.name),
                plain(subject),
                summary.source_format,
                str(summary.rows_read),
                str(summary.inserted),
                str(summary.duplicate),
                str(summary.rejected),
                span(*summary.time_range) if summary.time_range else "-",
            )
        console().print(listing)


def _show_problems(outcomes: list[Outcome]) -> None:
    for path, summary, error in outcomes:
        for warning in summary.warnings if summary else []:
            alert(f"warning: {path.name}: {warning}", err=True, style="yellow")
        if error:
            alert(f"error: {path.name}: {error}", err=True, style="red")
