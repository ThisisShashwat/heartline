"""`heartline gaps`: where the time between heartbeats goes, and what each engine does with it."""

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
from heartline.commands.render import console, fail, local, plain, table
from heartline.durations.base import EngineParams, check_zone
from heartline.durations.registry import ENGINES
from heartline.sessions.gaps import (
    DEFAULT_TOP,
    Bin,
    EngineGaps,
    GapReport,
    LongGap,
    build_gap_report,
)

ENGINE_NAMES = ", ".join(ENGINES)


def gaps(
    engine: Annotated[
        list[str] | None,
        typer.Option(
            help=f"An engine to measure with, repeatable. All when left out: {ENGINE_NAMES}."
        ),
    ] = None,
    timeout: Annotated[
        float | None,
        typer.Option(help="Timeout in seconds for every engine. Each engine's own when left out."),
    ] = None,
    tz: Annotated[
        str,
        typer.Option(
            help="Time zone the times are shown in, and in which a date in --since or --until is "
            "read. Also where the wakapi engine starts a new duration."
        ),
    ] = "UTC",
    scope: ScopeOption = "all",
    since: SinceOption = None,
    until: UntilOption = None,
    subject: SubjectOption = None,
    top: Annotated[int, typer.Option(min=1, help="Longest gaps to list.")] = DEFAULT_TOP,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """The gaps between heartbeats: a histogram, the longest, and what each engine cuts."""
    try:
        check_zone(tz)
        params = EngineParams(timeout, tz=tz, window=window(since, until, tz), scope=scope)
        with open_readonly(db) as con:
            report = build_gap_report(con, subject, engine, params, top)
    except ValueError as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps(_as_dict(report), indent=2))
    else:
        _print(report, tz)


def _print(report: GapReport, tz: str) -> None:
    console().print(plain(f"subject {report.subject}, {report.gaps} gaps between heartbeats"))
    histogram = table(None, "gap", "gaps", "share", "gap seconds")
    for bin_ in report.bins:
        histogram.add_row(
            plain(_range(bin_)), str(bin_.gaps), f"{bin_.share:.1%}", f"{bin_.seconds:.3f}"
        )
    console().print(histogram)
    console().print(plain(f"longest gaps, times in {tz}"))
    longest = table(None, "#", "start", "end", "gap s")
    longest.add_column("project before")
    longest.add_column("project after")
    for rank, gap in enumerate(report.longest, 1):
        longest.add_row(
            str(rank),
            plain(local(gap.start, tz)),
            plain(local(gap.end, tz)),
            f"{gap.gap_s:.3f}",
            plain(_project(gap.project_before)),
            plain(_project(gap.project_after)),
        )
    console().print(longest)
    console().print(_engines_table(report.engines))
    for note in _NOTES:
        console().print(plain(note))


_NOTES = (
    "A bin includes its upper edge: a gap of exactly 120 s is in (60, 120].",
    "at or above: gaps of at least the engine's timeout. short of full: gaps it credits less than",
    "all of. lost s is what those gaps are short by. wakapi leaves some heartbeats out first.",
)


def _range(bin_: Bin) -> str:
    if bin_.low is None:
        return "0 s"
    if bin_.high is None:
        return f"> {bin_.low:g} s"
    return f"({bin_.low:g}, {bin_.high:g}] s"


def _project(value: str | None) -> str:
    return "(none)" if value is None else value


def _engines_table(engines: list[EngineGaps]):
    result = table(None, "engine", "timeout s", "gaps", "at or above", "short of full", "lost s")
    for used in engines:
        share = used.at_or_above_share
        above = f"{used.at_or_above} ({'-' if share is None else format(share, '.1%')})"
        result.add_row(
            plain(f"{used.name} ({used.fidelity})"),
            f"{used.timeout_s:g}",
            str(used.gaps),
            above,
            str(used.short_of_full),
            f"{used.lost_s:.3f}",
        )
    return result


def _as_dict(report: GapReport) -> dict:
    return {
        "subject": report.subject,
        "gaps": report.gaps,
        "bins": [_bin_dict(bin_) for bin_ in report.bins],
        "longest": [_long_dict(gap) for gap in report.longest],
        "engines": [_engine_dict(used) for used in report.engines],
    }


def _bin_dict(bin_: Bin) -> dict:
    return {
        "low_s": bin_.low,
        "high_s": bin_.high,
        "gaps": bin_.gaps,
        "seconds": bin_.seconds,
        "share": bin_.share,
    }


def _long_dict(gap: LongGap) -> dict:
    return {
        "start": gap.start,
        "end": gap.end,
        "gap_s": gap.gap_s,
        "project_before": gap.project_before,
        "project_after": gap.project_after,
    }


def _engine_dict(used: EngineGaps) -> dict:
    return {
        "engine": used.name,
        "fidelity": used.fidelity,
        "timeout_s": used.timeout_s,
        "gaps": used.gaps,
        "at_or_above": used.at_or_above,
        "at_or_above_share": used.at_or_above_share,
        "short_of_full": used.short_of_full,
        "lost_s": used.lost_s,
    }
