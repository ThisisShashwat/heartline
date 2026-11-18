"""`heartline runs`: the labelled agent runs and what each one's window holds."""

import json
from pathlib import Path
from typing import Annotated

import typer

from heartline.commands.opening import open_readonly, open_writable
from heartline.commands.options import DEFAULT_DB, DbOption, ScopeOption
from heartline.commands.render import console, fail, local, plain, table
from heartline.durations.base import EngineParams, check_zone
from heartline.durations.registry import ENGINES
from heartline.transcripts.runreport import RunRow, WindowCredit, build_runs_report
from heartline.transcripts.runs import NEVER, read_runs, save_runs

ENGINE_NAMES = ", ".join(ENGINES)

app = typer.Typer(
    help="The labelled agent runs of runs.jsonl and what each one's window holds.",
    invoke_without_command=True,
)


@app.callback()
def runs(
    ctx: typer.Context,
    observed: Annotated[
        str | None, typer.Option(help="Subject of the heartbeats Hackatime recorded.")
    ] = None,
    predicted: Annotated[
        str | None,
        typer.Option(help="Subject of the predicted heartbeats (`transcripts predict`)."),
    ] = None,
    engine: Annotated[
        list[str] | None,
        typer.Option(help=f"An engine to credit with, repeatable: {ENGINE_NAMES}. hackatime."),
    ] = None,
    timeout: Annotated[
        float | None,
        typer.Option(help="Timeout in seconds for every engine. Each engine's own when left out."),
    ] = None,
    tz: Annotated[str, typer.Option(help="Time zone the times are shown in.")] = "UTC",
    scope: ScopeOption = "all",
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """List the saved runs with their label and window, and the time credited in each window."""
    if ctx.invoked_subcommand is not None:
        return
    try:
        check_zone(tz)
        params = EngineParams(timeout, tz=tz, scope=scope)
        with open_readonly(db) as con:
            rows = build_runs_report(con, observed, predicted, engine, params)
    except ValueError as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps([_as_dict(row) for row in rows], indent=2))
    elif not rows:
        console().print(plain("no runs saved: `heartline runs load runs.jsonl` first."))
    else:
        _print(rows, tz)


@app.command()
def load(
    file: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, help="A runs.jsonl, such as runs.jsonl."),
    ],
    db: DbOption = DEFAULT_DB,
) -> None:
    """Save the runs of a runs.jsonl in the database. The file is only read, never written.

    A run that is saved already is replaced, so loading the file again gives a run that was open
    its end. A line that gives nothing is counted and skipped.
    """
    found = read_runs(file)
    with open_writable(db) as con:
        save_runs(con, found.runs)
    open_runs = sum(run.open for run in found.runs)
    console().print(
        plain(
            f"{len(found.runs)} runs saved from {file.name}, {open_runs} with no end event, "
            f"{found.skipped} lines skipped."
        )
    )


def _print(rows: list[RunRow], tz: str) -> None:
    kinds = [kind for kind in ("observed", "predicted") if _has(rows, kind)]
    given = [c for row in rows for c in (row.observed, row.predicted) if c is not None]
    engines = list(given[0].credited_s) if given else []
    headers = ["run", "task", "label", f"start ({tz})", f"end ({tz})", "status"]
    for kind in kinds:
        headers += [f"{kind} n", *(f"{kind} {name} s" for name in engines)]
    listing = table(None, *headers)
    for row in rows:
        cells = [
            row.run.run_id,
            row.run.task or "",
            row.run.mode or "",
            local(row.start, tz),
            "-" if row.run.ended_at is None else local(row.run.ended_at, tz),
            row.run.status,
        ]
        for kind in kinds:
            credit = getattr(row, kind)
            cells += [str(credit.heartbeats), *(f"{credit.credited_s[n]:.3f}" for n in engines)]
        listing.add_row(*(plain(cell) for cell in cells))
    console().print(listing)
    console().print(plain("A run with no end event owns the time until the next run starts."))


def _has(rows: list[RunRow], kind: str) -> bool:
    return any(getattr(row, kind) is not None for row in rows)


def _as_dict(row: RunRow) -> dict:
    run = row.run
    return {
        "run_id": run.run_id,
        "task": run.task,
        "label": run.mode,
        "model": run.model,
        "claude": run.claude,
        "wakatime_cli": run.wakatime_cli,
        "session_id": run.session_id,
        "exit_code": run.exit_code,
        "is_error": run.is_error,
        "status": run.status,
        "start": row.start,
        "end": run.ended_at,
        "window_end": None if row.end == NEVER else row.end,
        "observed": _credit_dict(row.observed),
        "predicted": _credit_dict(row.predicted),
    }


def _credit_dict(credit: WindowCredit | None) -> dict | None:
    if credit is None:
        return None
    return {"heartbeats": credit.heartbeats, "credited_s": credit.credited_s}
