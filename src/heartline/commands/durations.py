"""`heartline durations`: the time an engine credits, in total and per group."""

import json
from typing import Annotated

import typer

from heartline.commands.opening import open_readonly
from heartline.commands.options import DEFAULT_DB, DbOption, instant
from heartline.commands.render import console, fail, plain, table
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.durations.report import Report, Total, build_report

app = typer.Typer(
    help="The time a duration engine credits, in total and per group.",
    invoke_without_command=True,
)

NEVER = float("inf")


@app.callback()
def durations(
    ctx: typer.Context,
    engine: Annotated[str, typer.Option(help=f"One of: {', '.join(ENGINES)}.")] = "hackatime",
    timeout: Annotated[
        float | None, typer.Option(help="Timeout in seconds. The engine's own when left out.")
    ] = None,
    group_by: Annotated[
        list[str] | None,
        typer.Option(
            help="A heartbeat column to measure gaps within, such as project. Repeatable."
        ),
    ] = None,
    scope: Annotated[
        str, typer.Option(help="Which heartbeats count: all, coding_only, ...")
    ] = "all",
    since: Annotated[
        float | None,
        typer.Option(parser=instant, metavar="WHEN", help="Start of the window, included."),
    ] = None,
    until: Annotated[
        float | None,
        typer.Option(parser=instant, metavar="WHEN", help="End of the window, not included."),
    ] = None,
    subject: Annotated[
        str | None, typer.Option(help="Whose heartbeats. The only stored subject when left out.")
    ] = None,
    limit: Annotated[int, typer.Option(min=1, help="Groups to show in the table.")] = 20,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON, all groups.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Credited time for one subject under one engine, with the engine's trust label."""
    if ctx.invoked_subcommand is not None:
        return
    window = None
    if since is not None or until is not None:
        window = (-NEVER if since is None else since, NEVER if until is None else until)
    try:
        params = EngineParams(timeout, tuple(group_by or ()), window=window, scope=scope)
        with open_readonly(db) as con:
            report = build_report(con, subject, engine, params)
    except ValueError as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps(_as_dict(report), indent=2))
    else:
        _print(report, limit)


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
    note = "Gaps are measured inside each group, so the groups do not add up to the total."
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
