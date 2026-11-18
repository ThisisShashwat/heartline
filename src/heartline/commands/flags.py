"""`heartline flags`: rule-based evidence for a reviewer, never a verdict."""

import json
import textwrap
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
from heartline.commands.render import console, fail, local, plain, table
from heartline.durations.base import EngineParams, check_zone
from heartline.flags.evaluate import (
    DEFAULT_LIMIT,
    Evidence,
    FlagReport,
    FlagResult,
    build_flag_report,
)
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S

FLAG_IDS = ", ".join(flag.id for flag in all_flags())
CAVEAT_WIDTH = 100


def flags(
    flag: Annotated[
        list[str] | None,
        typer.Option(help=f"A flag to check, repeatable. All when left out: {FLAG_IDS}."),
    ] = None,
    tz: Annotated[
        str,
        typer.Option(
            help="Time zone the times are shown in, and in which a date in --since or --until is "
            "read."
        ),
    ] = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    subject: SubjectOption = None,
    limit: Annotated[
        int, typer.Option(min=0, help="Evidence rows to show for each flag.")
    ] = DEFAULT_LIMIT,
    threshold: Annotated[
        float,
        typer.Option(help="Seconds without a heartbeat that end a session, for the session flags."),
    ] = DEFAULT_THRESHOLD_S,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """The flags: what in the data a reviewer may want to look at, each with its evidence."""
    try:
        check_zone(tz)
        params = EngineParams(tz=tz, window=window(since, until, tz), scope=scope)
        with open_readonly(db) as con:
            report = build_flag_report(con, subject, flag, params, limit, threshold_s=threshold)
    except ValueError as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps(_as_dict(report), indent=2))
    else:
        _print(report, tz)


def _print(report: FlagReport, tz: str) -> None:
    console().print(plain(f"subject {report.subject}, {len(report.results)} flags checked"))
    console().print(plain(NOT_A_VERDICT))
    summary = table(None, "flag", "evidence", "what the evidence shows")
    for result in report.results:
        summary.add_row(plain(result.flag.id), str(result.count), plain(result.flag.description))
    console().print(summary)
    for result in report.results:
        if result.count:
            _print_evidence(result, tz)


def _print_evidence(result: FlagResult, tz: str) -> None:
    flag = result.flag
    settings = ", ".join(f"{name}={value:g}" for name, value in result.settings.items())
    rows_word = "row" if result.count == 1 else "rows"
    console().print(plain(f"{flag.id}: {result.count} evidence {rows_word} ({settings})"))
    # Wrapped here and not by Rich, which leaves a space at the end of a wrapped line.
    for line in textwrap.wrap(f"could also be: {flag.caveat}", CAVEAT_WIDTH):
        console().print(plain(line))
    if result.evidence:
        rows = table(None, "time", "value", "detail")
        for row in result.evidence:
            rows.add_row(plain(local(row.start_time, tz)), f"{row.value:g}", plain(row.detail))
        console().print(rows)
    hidden = result.count - len(result.evidence)
    if hidden:
        console().print(plain(f"and {hidden} more, see --limit"))


def _as_dict(report: FlagReport) -> dict:
    return {
        "subject": report.subject,
        "note": NOT_A_VERDICT,
        "flags": [_result_dict(result) for result in report.results],
    }


def _result_dict(result: FlagResult) -> dict:
    return {
        "id": result.flag.id,
        "description": result.flag.description,
        "caveat": result.flag.caveat,
        "settings": result.settings,
        "evidence_count": result.count,
        "evidence": [_evidence_dict(row) for row in result.evidence],
    }


def _evidence_dict(row: Evidence) -> dict:
    return {
        "seq": row.seq,
        "start_time": row.start_time,
        "end_time": row.end_time,
        "value": row.value,
        "detail": row.detail,
    }
