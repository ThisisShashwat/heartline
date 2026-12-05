"""`heartline flags`: rule-based evidence for a reviewer, never a verdict."""

from pathlib import Path
from typing import Annotated

import typer

from heartline.commands import outputs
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
from heartline.commands.render import console, emit_json, local, note, plain, table
from heartline.commands.selection import warn_if_nothing_selected
from heartline.durations.base import EngineParams, check_zone
from heartline.flags.evaluate import DEFAULT_LIMIT, FlagReport, FlagResult, build_flag_report
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.report import as_dict, render_markdown
from heartline.flags.rules import all_flags
from heartline.flags.thresholds import DEFAULT_FILE, thresholds_for
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S

FLAG_IDS = ", ".join(flag.id for flag in all_flags())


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
        float | None,
        typer.Option(
            help="Seconds without a heartbeat that end a session, for the session flags. "
            f"{DEFAULT_THRESHOLD_S:g} when left out and the config does not set it."
        ),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option(
            dir_okay=False,
            help=f"A TOML file of thresholds. ./{DEFAULT_FILE} is read when it exists.",
        ),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print a JSON report.")] = False,
    as_markdown: Annotated[
        bool, typer.Option("--markdown", help="Print a Markdown report.")
    ] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """The flags: what in the data a reviewer may want to look at, each with its evidence."""
    if as_json and as_markdown:
        raise ValueError("choose one of --json and --markdown")
    check_zone(tz)
    settings = thresholds_for(config)
    threshold = settings.threshold(threshold)
    params = EngineParams(tz=tz, window=window(since, until, tz), scope=scope)
    with open_readonly(db) as con:
        warn_if_nothing_selected(con, subject, params)
        report = build_flag_report(
            con, subject, flag, params, limit, settings.flags, threshold_s=threshold
        )
    if as_json:
        emit_json(outputs.Flags, as_dict(report))
    elif as_markdown:
        typer.echo(render_markdown(report), nl=False)
    else:
        _print(report, tz)


def _heading(report: FlagReport) -> str:
    """How many flags were checked and how many of them have evidence: on a clean subject the
    table is a column of zeros, and this says so before the reader has to scan it."""
    checked = len(report.results)
    found = sum(1 for result in report.results if result.count)
    return (
        f"subject {report.subject}, {checked} {'flag' if checked == 1 else 'flags'} checked, "
        f"{found or 'none'} with evidence"
    )


def _print(report: FlagReport, tz: str) -> None:
    console().print(plain(_heading(report)))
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
    note(f"could also be: {flag.caveat}")
    if result.evidence:
        rows = table(None, "time", "value", "detail", nowrap=("time",))
        for row in result.evidence:
            rows.add_row(plain(local(row.start_time, tz)), f"{row.value:g}", plain(row.detail))
        console().print(rows)
    hidden = result.count - len(result.evidence)
    if hidden:
        console().print(plain(f"and {hidden} more, see --limit"))
