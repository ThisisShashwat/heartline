"""`heartline sessions`: runs of work, with what each duration engine credits for them."""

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
from heartline.sessions.metrics import (
    EngineUsed,
    SessionMetrics,
    SessionReport,
    Share,
    build_session_report,
)
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S

ENGINE_NAMES = ", ".join(ENGINES)


def sessions(
    threshold: Annotated[
        float, typer.Option(help="Seconds without a heartbeat that end a session.")
    ] = DEFAULT_THRESHOLD_S,
    engine: Annotated[
        list[str] | None,
        typer.Option(
            help=f"An engine to credit with, repeatable. All of them when left out: {ENGINE_NAMES}."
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
    min_seconds: Annotated[
        float, typer.Option(min=0, help="Leave out sessions with less wall time than this.")
    ] = 0.0,
    limit: Annotated[int, typer.Option(min=1, help="Most recent sessions to show.")] = 20,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON, every session.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Sessions of one subject: span, heartbeats, credit under each engine, writes and mix."""
    try:
        check_zone(tz)
        params = EngineParams(timeout, tz=tz, window=window(since, until, tz), scope=scope)
        with open_readonly(db) as con:
            report = build_session_report(con, subject, engine, params, threshold)
    except ValueError as error:
        fail(str(error))
    kept = [s for s in report.sessions if s.wall_s >= min_seconds]
    if as_json:
        typer.echo(json.dumps(_as_dict(report, kept, tz), indent=2))
    else:
        _print(report, kept, tz, limit, min_seconds)


def _print(
    report: SessionReport, kept: list[SessionMetrics], tz: str, limit: int, min_seconds: float
) -> None:
    gap = f"{report.threshold_s:g} s"
    console().print(
        plain(f"subject {report.subject}, a session ends after {gap} without a heartbeat")
    )
    names = [engine.name for engine in report.engines]
    listing = table(None, "#", f"start ({tz})", "wall s", "heartbeats")
    for name in names:
        listing.add_column(f"{name} s (ratio)")
    for column in ("writes", "project", "language"):
        listing.add_column(column)
    for session in kept[-limit:][::-1]:
        listing.add_row(
            str(session.session),
            plain(local(session.start, tz)),
            f"{session.wall_s:.3f}",
            str(session.heartbeats),
            *(_credit_cell(session, name) for name in names),
            _ratio_cell(session.write_ratio),
            plain(_mix_cell(session.projects)),
            plain(_mix_cell(session.languages)),
        )
    console().print(listing)
    console().print(_engines_table(report.engines))
    for note in _notes(report, kept, limit, min_seconds):
        console().print(plain(note))


def _credit_cell(session: SessionMetrics, engine: str) -> str:
    return f"{session.credited_s[engine]:.3f} ({_ratio_cell(session.credit_ratio(engine))})"


def _ratio_cell(ratio: float | None) -> str:
    return "-" if ratio is None else f"{ratio:.2f}"


def _mix_cell(shares: list[Share]) -> str:
    """The most common value and its share, and how many other values there are."""
    top = shares[0]
    label = "(none)" if top.value is None else top.value
    others = f" +{len(shares) - 1}" if len(shares) > 1 else ""
    return f"{label} {top.share:.0%}{others}"


def _engines_table(engines: list[EngineUsed]):
    totals = table(
        None, "engine", "timeout s", "inside sessions s", "between sessions s", "total s"
    )
    for used in engines:
        totals.add_row(
            plain(f"{used.name} ({used.fidelity})"),
            f"{used.timeout_s:g}",
            f"{used.inside_s:.3f}",
            f"{used.between_s:.3f}",
            f"{used.total_s:.3f}",
        )
    return totals


def _notes(
    report: SessionReport, kept: list[SessionMetrics], limit: int, min_seconds: float
) -> list[str]:
    notes = [
        "s (ratio): what the engine credits for the gaps inside the session, and that over wall s.",
        "Between sessions is the credit of the gap into each session's first heartbeat.",
        "A ratio of - is a session of one instant. writes is the share of heartbeats that write,",
        "among those that say. project and language: the most common value, and how many others.",
    ]
    if len(kept) > limit:
        notes.append(f"{len(kept) - limit} older sessions, see --limit or --json.")
    short = len(report.sessions) - len(kept)
    if short:
        notes.append(
            f"{short} sessions with less than {min_seconds:g} s of wall time are not listed."
        )
    return notes


def _as_dict(report: SessionReport, kept: list[SessionMetrics], tz: str) -> dict:
    return {
        "subject": report.subject,
        "threshold_s": report.threshold_s,
        "tz": tz,
        "engines": [
            {
                "engine": used.name,
                "fidelity": used.fidelity,
                "timeout_s": used.timeout_s,
                "inside_s": used.inside_s,
                "between_s": used.between_s,
                "total_s": used.total_s,
            }
            for used in report.engines
        ],
        "sessions": [_session_dict(session) for session in kept],
    }


def _session_dict(session: SessionMetrics) -> dict:
    return {
        "session": session.session,
        "start": session.start,
        "end": session.end,
        "wall_s": session.wall_s,
        "heartbeats": session.heartbeats,
        "write_ratio": session.write_ratio,
        "credit": {
            name: {"credited_s": credited, "ratio": session.credit_ratio(name)}
            for name, credited in session.credited_s.items()
        },
        "projects": [_share_dict(share) for share in session.projects],
        "languages": [_share_dict(share) for share in session.languages],
    }


def _share_dict(share: Share) -> dict:
    return {"value": share.value, "heartbeats": share.heartbeats, "share": share.share}
