"""`heartline breakdown`: credited time split by project, language, category and so on."""

import json
from typing import Annotated

import typer

from heartline.commands.opening import open_readonly
from heartline.commands.options import (
    DEFAULT_DB,
    DbOption,
    ScopeOption,
    SinceOption,
    SubjectOption,
    UntilOption,
    window,
)
from heartline.commands.render import console, fail, plain, table
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.sessions.breakdown import (
    ATTRIBUTIONS,
    BREAKDOWN_COLUMNS,
    GROUP,
    Breakdown,
    Row,
    build_breakdown,
)

ENGINE_NAMES = ", ".join(ENGINES)
# What `lost_s` is below this is rounding, not a loss: gaps are summed in different orders.
NOISE_S = 0.0005


def breakdown(
    by: Annotated[str, typer.Option(help=f"What to split by: {', '.join(BREAKDOWN_COLUMNS)}.")],
    attribution: Annotated[
        str,
        typer.Option(
            help="group: gaps are measured inside each group, as the engine's group_by does "
            "(hackatime: R2). owner: each gap is credited to the heartbeat the engine gives it "
            "to, so the rows add up to the total (hackatime: attributed_durations_by)."
        ),
    ] = GROUP,
    engine: Annotated[str, typer.Option(help=f"One of: {ENGINE_NAMES}.")] = "hackatime",
    timeout: Annotated[
        float | None, typer.Option(help="Timeout in seconds. The engine's own when left out.")
    ] = None,
    tz: Annotated[
        str,
        typer.Option(
            help="Time zone a date in --since or --until is read in, and where the wakapi engine "
            "starts a new duration."
        ),
    ] = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    subject: SubjectOption = None,
    limit: Annotated[int, typer.Option(min=1, help="Rows to show in the table.")] = 20,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON, every row.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Credited time per project, language, category, editor, operating system or machine."""
    try:
        params = EngineParams(timeout, tz=tz, window=window(since, until, tz), scope=scope)
        with open_readonly(db) as con:
            result = build_breakdown(con, subject, engine, by, attribution, params)
    except ValueError as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps(_as_dict(result), indent=2))
    else:
        _print(result, limit)


def _print(result: Breakdown, limit: int) -> None:
    label = f"{result.engine} ({result.fidelity}), timeout {result.timeout_s:g} s"
    console().print(plain(f"{label}, subject {result.subject}"))
    console().print(plain(f"credited time by {result.by}, attribution {result.attribution}"))
    for line in result.rule:
        console().print(plain(line))
    listing = table(None, result.by, "heartbeats", "credited s", "server s", "share")
    for row in result.rows[:limit]:
        listing.add_row(
            plain(_label(row)),
            str(row.heartbeats),
            f"{row.credited_s:.3f}",
            str(row.server_s),
            _share(row),
        )
    console().print(listing)
    for line in _loss_lines(result):
        console().print(plain(line))
    if len(result.rows) > limit:
        console().print(plain(f"{len(result.rows) - limit} more rows, see --limit or --json."))


def _label(row: Row) -> str:
    return "(none)" if row.value is None else row.value


def _share(row: Row) -> str:
    return "-" if row.share is None else f"{row.share:.1%}"


def _loss_lines(result: Breakdown) -> list[str]:
    """How far the rows are from the total, and why, a short sentence a line."""
    rows, total, lost = result.grouped_s, result.total_s, result.lost_s
    if abs(lost) < NOISE_S:
        return [f"The rows add up to the total, {total:.3f} s."]
    adds = f"The rows add up to {rows:.3f} s against {total:.3f} s ungrouped"
    if lost > 0:
        return [
            f"{adds}: {lost:.3f} s ({lost / total:.1%}) lost.",
            "A gap that crosses groups belongs to no group.",
        ]
    return [
        f"{adds}: {-lost:.3f} s more.",
        "A group's gap can span the heartbeats of another group.",
    ]


def _as_dict(result: Breakdown) -> dict:
    return {
        "subject": result.subject,
        "engine": result.engine,
        "fidelity": result.fidelity,
        "timeout_s": result.timeout_s,
        "by": result.by,
        "attribution": result.attribution,
        "attributions": list(ATTRIBUTIONS),
        "rule": result.rule,
        "total_s": result.total_s,
        "grouped_s": result.grouped_s,
        "lost_s": result.lost_s,
        "rows": [
            {
                "value": row.value,
                "heartbeats": row.heartbeats,
                "credited_s": row.credited_s,
                "server_s": row.server_s,
                "share": row.share,
            }
            for row in result.rows
        ],
    }
