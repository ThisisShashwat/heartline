"""`heartline durations`: the time an engine credits, in total and per group."""

import json
from typing import Annotated

import typer

from heartline.commands.opening import open_readonly
from heartline.commands.options import DEFAULT_DB, DbOption, instant
from heartline.commands.render import console, fail, plain, table
from heartline.durations.base import DAY, EngineParams, server_integer
from heartline.durations.compare import Comparison, Side, explain
from heartline.durations.registry import ENGINES
from heartline.durations.report import Report, Total, build_comparison, build_report

app = typer.Typer(
    help="The time a duration engine credits, in total and per group.",
    invoke_without_command=True,
)

NEVER = float("inf")
ENGINE_NAMES = ", ".join(ENGINES)

ScopeOption = Annotated[str, typer.Option(help="Which heartbeats count: all, coding_only, ...")]
TzOption = Annotated[
    str,
    typer.Option(
        help="Time zone of local days, such as Asia/Kolkata: for --group-by day, and where the "
        "wakapi engine starts a new duration."
    ),
]
# The window is parsed after `--tz` is known: a date or a time with no offset is local to it.
BOUND_HELP = " Epoch seconds, a date or an ISO 8601 time; with no offset it is local to --tz."
SinceOption = Annotated[
    str | None,
    typer.Option(metavar="WHEN", help="Start of the window, included." + BOUND_HELP),
]
UntilOption = Annotated[
    str | None,
    typer.Option(metavar="WHEN", help="End of the window, not included." + BOUND_HELP),
]
SubjectOption = Annotated[
    str | None, typer.Option(help="Whose heartbeats. The only stored subject when left out.")
]


@app.callback()
def durations(
    ctx: typer.Context,
    engine: Annotated[str, typer.Option(help=f"One of: {ENGINE_NAMES}.")] = "hackatime",
    timeout: Annotated[
        float | None, typer.Option(help="Timeout in seconds. The engine's own when left out.")
    ] = None,
    group_by: Annotated[
        list[str] | None,
        typer.Option(
            help="A heartbeat column to measure gaps within, such as project, or day for the "
            "local day (see --tz). Repeatable."
        ),
    ] = None,
    tz: TzOption = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    subject: SubjectOption = None,
    limit: Annotated[int, typer.Option(min=1, help="Groups to show in the table.")] = 20,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON, all groups.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Credited time for one subject under one engine, with the engine's trust label."""
    if ctx.invoked_subcommand is not None:
        return
    try:
        params = EngineParams(
            timeout, tuple(group_by or ()), tz, window=_window(since, until, tz), scope=scope
        )
        with open_readonly(db) as con:
            report = build_report(con, subject, engine, params)
    except ValueError as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps(_as_dict(report), indent=2, default=str))
    else:
        _print(report, limit)


@app.command()
def compare(
    a: Annotated[
        str, typer.Argument(metavar="ENGINE_A", help=f"The first engine, one of: {ENGINE_NAMES}.")
    ],
    b: Annotated[str, typer.Argument(metavar="ENGINE_B", help="The second engine.")],
    timeout: Annotated[
        float | None,
        typer.Option(help="Timeout in seconds for both. Each engine's own when left out."),
    ] = None,
    tz: TzOption = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    subject: SubjectOption = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Why two engines credit different time: their credit per heartbeat, by pair of outcomes."""
    try:
        params = EngineParams(timeout, tz=tz, window=_window(since, until, tz), scope=scope)
        with open_readonly(db) as con:
            used, comparison = build_comparison(con, subject, a, b, params)
    except ValueError as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps(_comparison_dict(used, comparison), indent=2))
    else:
        _print_comparison(used, comparison)


def _window(since: str | None, until: str | None, tz: str) -> tuple[float, float] | None:
    if since is None and until is None:
        return None
    start = -NEVER if since is None else _bound(since, tz, "--since")
    end = NEVER if until is None else _bound(until, tz, "--until")
    return (start, end)


def _bound(text: str, tz: str, option: str) -> float:
    try:
        return instant(text, tz)
    except typer.BadParameter as error:
        raise typer.BadParameter(error.message, param_hint=option) from None


def _print_comparison(subject: str, comparison: Comparison) -> None:
    a, b = comparison.a, comparison.b
    console().print(plain(f"{_side_label(a)} against {_side_label(b)}, subject {subject}"))
    totals = table(None, "engine", "credited s", "server s")
    for side in (a, b):
        totals.add_row(
            plain(side.engine), f"{side.credited_s:.3f}", str(server_integer(side.credited_s))
        )
    console().print(totals)
    pairs = table(None, a.engine, b.engine, "heartbeats", f"{a.engine} s", f"{b.engine} s")
    pairs.add_column("difference s")
    pairs.add_column("what happened")
    for pair in comparison.pairs:
        pairs.add_row(
            plain(pair.outcome_a),
            plain(pair.outcome_b),
            str(pair.heartbeats),
            f"{pair.credit_a_s:.3f}",
            f"{pair.credit_b_s:.3f}",
            f"{pair.difference_s:+.3f}",
            plain(explain(comparison, pair)),
        )
    console().print(pairs)
    console().print(plain(f"Difference is {b.engine} minus {a.engine}, in seconds."))


def _side_label(side: Side) -> str:
    return f"{side.engine} ({side.fidelity}, timeout {side.timeout_s:g} s)"


def _comparison_dict(subject: str, comparison: Comparison) -> dict:
    def side(entry: Side) -> dict:
        return {
            "engine": entry.engine,
            "fidelity": entry.fidelity,
            "timeout_s": entry.timeout_s,
            "credited_s": entry.credited_s,
            "server_s": server_integer(entry.credited_s),
        }

    return {
        "subject": subject,
        "a": side(comparison.a),
        "b": side(comparison.b),
        "pairs": [
            {
                "outcome_a": pair.outcome_a,
                "outcome_b": pair.outcome_b,
                "heartbeats": pair.heartbeats,
                "credit_a_s": pair.credit_a_s,
                "credit_b_s": pair.credit_b_s,
                "difference_s": pair.difference_s,
                "explanation": explain(comparison, pair),
            }
            for pair in comparison.pairs
        ],
    }


def _print(report: Report, limit: int) -> None:
    label = f"{report.engine} ({report.fidelity}), timeout {report.timeout_s:g} s"
    console().print(plain(f"{label}, subject {report.subject}"))
    console().print(plain(report.description))
    console().print(_totals_table(None, report.total))
    if report.groups:
        groups = table(None, *report.group_by, "heartbeats", "credited s", "server s", "lost s")
        for values, total in report.groups[:limit]:
            groups.add_row(*(plain(value) for value in values), *_cells(total))
        console().print(groups)
        console().print(plain(_group_note(report, limit)))


def _totals_table(title: str | None, total: Total):
    summary = table(title, "heartbeats", "credited s", "server s", "lost s")
    summary.add_row(*_cells(total))
    return summary


def _cells(total: Total) -> list[str]:
    return [
        str(total.heartbeats),
        f"{total.credited_s:.3f}",
        str(total.server_s),
        f"{total.lost_s:.3f}",
    ]


def _group_note(report: Report, limit: int) -> str:
    note = report.grouping
    if DAY in report.group_by:
        note += f" Days are in {report.tz}, and a gap across midnight is credited to no day."
    hidden = len(report.groups) - limit
    return note if hidden <= 0 else f"{note} {hidden} more groups, see --limit or --json."


def _as_dict(report: Report) -> dict:
    return {
        "subject": report.subject,
        "engine": report.engine,
        "fidelity": report.fidelity,
        "description": report.description,
        "timeout_s": report.timeout_s,
        "total": _total_dict(report.total),
        "group_by": list(report.group_by),
        "tz": report.tz,
        "groups": [
            {"group": dict(zip(report.group_by, values, strict=True)), **_total_dict(total)}
            for values, total in report.groups
        ],
    }


def _total_dict(total: Total) -> dict:
    return {
        "heartbeats": total.heartbeats,
        "credited_s": total.credited_s,
        "server_s": total.server_s,
        "lost_s": total.lost_s,
    }
