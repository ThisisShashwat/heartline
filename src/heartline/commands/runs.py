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
from heartline.transcripts.verify import DEFAULT_TOLERANCE_S, RunValidation, validate_runs

ENGINE_NAMES = ", ".join(ENGINES)

EngineOption = Annotated[
    list[str] | None,
    typer.Option(help=f"An engine to credit with, repeatable: {ENGINE_NAMES}. hackatime."),
]
TzOption = Annotated[str, typer.Option(help="Time zone the times are shown in.")]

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
    engine: EngineOption = None,
    timeout: Annotated[
        float | None,
        typer.Option(help="Timeout in seconds for every engine. Each engine's own when left out."),
    ] = None,
    tz: TzOption = "UTC",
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


@app.command()
def validate(
    observed: Annotated[str, typer.Option(help="Subject of the heartbeats Hackatime recorded.")],
    predicted: Annotated[
        str, typer.Option(help="Subject of the predicted heartbeats (`transcripts predict`).")
    ],
    tolerance: Annotated[
        float,
        typer.Option(help="Most seconds apart for a predicted and an observed heartbeat to pair."),
    ] = DEFAULT_TOLERANCE_S,
    engine: EngineOption = None,
    tz: TzOption = "UTC",
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Check each run's predicted heartbeats against the observed ones of its window.

    Precision is the share of predicted heartbeats paired with an observed one, recall the share
    of observed `ai coding` heartbeats paired with a predicted one. The session columns count the
    heartbeats of the window whose `ai_session` is the run's session id, another, or none.
    """
    try:
        check_zone(tz)
        with open_readonly(db) as con:
            found = validate_runs(con, observed, predicted, engine, EngineParams(tz=tz), tolerance)
    except ValueError as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps([_validation_dict(v) for v in found], indent=2))
    elif not found:
        console().print(plain("no runs saved: `heartline runs load runs.jsonl` first."))
    else:
        _print_validation(found, tz)


def _print_validation(found: list[RunValidation], tz: str) -> None:
    engines = list(found[0].observed)
    headers = ["run", "task", f"start ({tz})", "predicted", "observed", "paired"]
    headers += ["precision", "recall", "session same/other/none", "unattributed", "key holds"]
    for side in ("observed", "predicted"):
        headers += [f"{side} {name} s" for name in engines]
    listing = table(None, *headers)
    for v in found:
        cells = [v.run.run_id, v.run.task or "", local(v.start, tz), *_matching_cells(v)]
        cells += [*_session_cells(v), *_credit_cells(v, engines)]
        listing.add_row(*(plain(cell) for cell in cells))
    console().print(listing)
    for note in _notes(found):
        console().print(plain(note))


def _matching_cells(v: RunValidation) -> list[str]:
    m = v.matching
    return [
        str(m.predicted),
        str(m.observed),
        str(m.matched),
        _ratio(m.precision),
        _ratio(m.recall),
    ]


def _session_cells(v: RunValidation) -> list[str]:
    key = v.session
    if key is None:
        return ["-", "-", "-"]
    holds = {True: "yes", False: "no", None: "no evidence"}[key.holds]
    return [f"{key.same}/{key.other}/{key.none}", _ratio(key.unattributed_share), holds]


def _credit_cells(v: RunValidation, engines: list[str]) -> list[str]:
    return [
        f"{side[name].credited_s:.3f}" for side in (v.observed, v.predicted) for name in engines
    ]


def _ratio(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def _notes(found: list[RunValidation]) -> list[str]:
    keys = [v.session for v in found if v.session is not None]
    holds = [key.holds for key in keys]
    return [
        f"Pairs: same type and entity, at most {found[0].tolerance_s:g} s apart, each used once.",
        "Runs where ai_session equals the run's session id: "
        f"holds {holds.count(True)}, fails {holds.count(False)}, no evidence {holds.count(None)}, "
        f"no session id {len(found) - len(keys)}.",
    ]


def _validation_dict(v: RunValidation) -> dict:
    return {
        "run_id": v.run.run_id,
        "task": v.run.task,
        "label": v.run.mode,
        "status": v.run.status,
        "start": v.start,
        "window_end": None if v.end == NEVER else v.end,
        "tolerance_s": v.tolerance_s,
        "matching": {
            "predicted": v.matching.predicted,
            "observed": v.matching.observed,
            "matched": v.matching.matched,
            "precision": v.matching.precision,
            "recall": v.matching.recall,
        },
        "session": None if v.session is None else _key_dict(v),
        "observed": _side_dict(v.observed),
        "predicted": _side_dict(v.predicted),
    }


def _key_dict(v: RunValidation) -> dict:
    key = v.session
    return {
        "session_id": v.run.session_id,
        "window": key.window,
        "same": key.same,
        "other": key.other,
        "none": key.none,
        "unattributed_share": key.unattributed_share,
        "holds": key.holds,
    }


def _side_dict(side: dict) -> dict:
    return {
        name: {"heartbeats": c.heartbeats, "credited_s": c.credited_s, "lost_s": c.lost_s}
        for name, c in side.items()
    }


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
