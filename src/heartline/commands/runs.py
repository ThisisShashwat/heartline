"""`heartline runs`: the labelled runs and what each one's window holds."""

from pathlib import Path
from typing import Annotated

import typer

from heartline.commands import outputs
from heartline.commands.group import make_app
from heartline.commands.opening import open_readonly, open_writable
from heartline.commands.options import DEFAULT_DB, DbOption, ScopeOption
from heartline.commands.render import alert, console, emit_json, local, plain, table
from heartline.durations.base import EngineParams, check_zone
from heartline.durations.registry import ENGINES
from heartline.transcripts.runends import Resolution, resolve_ends
from heartline.transcripts.runreport import RunRow, WindowCredit, build_runs_report
from heartline.transcripts.runs import NEVER, TRANSCRIPT, Run, read_runs, save_runs
from heartline.transcripts.verify import DEFAULT_TOLERANCE_S, RunValidation, as_dict, validate_runs

ENGINE_NAMES = ", ".join(ENGINES)
NO_END = "no end event, so it was killed or crashed, or it is the last run and still going"
KEEPS_THE_FIRST = "a run keeps its first start event and its first end event"
OWNS_THE_REST = "it owns the time until the next run starts, or all time after it if it is the last"

EngineOption = Annotated[
    list[str] | None,
    typer.Option(help=f"An engine to credit with, repeatable: {ENGINE_NAMES}. hackatime."),
]
TzOption = Annotated[str, typer.Option(help="Time zone the times are shown in.")]

app = make_app(
    help="The labelled runs of a runs.jsonl and what each one's window holds.",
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
    check_zone(tz)
    params = EngineParams(timeout, tz=tz, scope=scope)
    with open_readonly(db) as con:
        rows = build_runs_report(con, observed, predicted, engine, params)
    if as_json:
        emit_json(outputs.Runs, [_as_dict(row) for row in rows], rows="runs")
    elif not rows:
        console().print(plain("no runs saved: `heartline runs load runs.jsonl` first."))
    else:
        _print(rows, tz)


@app.command()
def load(
    file: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, help="A runs.jsonl: a start and an end line."),
    ],
    transcripts: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            file_okay=False,
            help="The folder of Claude Code transcripts (one `<session>.jsonl` each). A run with "
            "no end event takes its end from the last line of the transcript that started with it.",
        ),
    ] = None,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Save the runs of a runs.jsonl in the database. The file is only read, never written.

    A run that is saved already is replaced, so loading the file again gives a run that was open
    its end (and loading without --transcripts takes back an end a transcript gave). A line that
    gives nothing is counted and skipped. A run with no end event is incomplete: it is saved, and
    a line says what its end is or why it has none.
    """
    found = read_runs(file)
    runs, resolutions = found.runs, []
    if transcripts is not None:
        runs, resolutions = resolve_ends(found.runs, transcripts)
    with open_writable(db) as con:
        save_runs(con, runs)
    open_runs = sum(run.open for run in runs)
    console().print(
        plain(
            f"{len(runs)} runs saved from {file.name}, {open_runs} with no end event, "
            f"{found.skipped} lines skipped."
        )
    )
    for repeat in found.repeats:
        alert(
            f"warning: run {repeat.run_id} has a later {repeat.event} event (line "
            f"{repeat.line}), ignored: {KEEPS_THE_FIRST}."
        )
    for line in _load_notes(runs, resolutions):
        console().print(plain(line))


def _repeat_warnings(runs: list[Run]) -> list[str]:
    """One warning per run that had later start or end events when the file was loaded."""
    return [
        f"warning: run {run.run_id} had {run.repeats} later start or end "
        f"event{'s' * (run.repeats != 1)} ignored when it was loaded: {KEEPS_THE_FIRST}."
        for run in runs
        if run.repeats
    ]


def _load_notes(runs: list[Run], resolutions: list[Resolution]) -> list[str]:
    """One line per run with no end event: its end, or why it has none and what it owns instead."""
    asked = {resolution.run.run_id: resolution for resolution in resolutions}
    notes = []
    for run in (run for run in runs if run.open):
        if (resolution := asked.get(run.run_id)) is None:
            detail = f"no --transcripts folder was given; {OWNS_THE_REST}"
        elif resolution.found:
            detail = resolution.reason
        else:
            detail = f"{resolution.reason}; {OWNS_THE_REST}"
        notes.append(f"incomplete run {run.run_id}: no end event; {detail}.")
    return notes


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
    check_zone(tz)
    with open_readonly(db) as con:
        found = validate_runs(con, observed, predicted, engine, EngineParams(tz=tz), tolerance)
    if as_json:
        emit_json(outputs.RunsValidation, [as_dict(v) for v in found], rows="runs")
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
    listing = table(None, *headers, nowrap=(f"start ({tz})",))
    for v in found:
        cells = [v.run.run_id, v.run.task or "", local(v.start, tz), *_matching_cells(v)]
        cells += [*_session_cells(v), *_credit_cells(v, engines)]
        listing.add_row(*(plain(cell) for cell in cells))
    console().print(listing)
    runs = [v.run for v in found]
    for text in _notes(found):
        console().print(plain(text))
    for text in _repeat_warnings(runs):
        alert(text)
    for text in _incomplete_notes(runs, tz):
        console().print(plain(text))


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


def _print(rows: list[RunRow], tz: str) -> None:
    kinds = [kind for kind in ("observed", "predicted") if _has(rows, kind)]
    given = [c for row in rows for c in (row.observed, row.predicted) if c is not None]
    engines = list(given[0].credited_s) if given else []
    headers = ["run", "task", "label", f"start ({tz})", f"end ({tz})", "status"]
    for kind in kinds:
        headers += [f"{kind} n", *(f"{kind} {name} s" for name in engines)]
    listing = table(None, *headers, nowrap=(f"start ({tz})", f"end ({tz})"))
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
    for note in _incomplete_notes([row.run for row in rows], tz):
        console().print(plain(note))


def _incomplete_notes(runs: list[Run], tz: str) -> list[str]:
    """One line per run with no end event: where its end came from, or what it owns instead."""
    notes = []
    for run in (run for run in runs if run.open):
        if run.end_source == TRANSCRIPT:
            end = f"{local(run.ended_at, tz)} {tz}"
            detail = f"its end, {end}, is the last line of its transcript, session {run.session_id}"
        else:
            detail = f"no transcript gave its end, so {OWNS_THE_REST}"
        notes.append(f"Run {run.run_id} is incomplete: {NO_END}; {detail}.")
    return notes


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
        "end_source": run.end_source,
        "window_end": None if row.end == NEVER else row.end,
        "observed": _credit_dict(row.observed),
        "predicted": _credit_dict(row.predicted),
    }


def _credit_dict(credit: WindowCredit | None) -> dict | None:
    if credit is None:
        return None
    return {"heartbeats": credit.heartbeats, "credited_s": credit.credited_s}
