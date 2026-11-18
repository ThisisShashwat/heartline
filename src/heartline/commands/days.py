"""`heartline days`: credited time per local day, and the streak as Hackatime counts it."""

import json
from typing import Annotated

import typer

from heartline.commands.opening import open_readonly
from heartline.commands.options import DEFAULT_DB, DbOption, instant
from heartline.commands.render import console, fail, plain, table
from heartline.sessions.days import STREAK_DAY_SECONDS, STREAK_MAX_DAYS, Streak, build_streak


def days(
    tz: Annotated[str, typer.Option(help="Time zone of the days, such as Asia/Kolkata.")] = "UTC",
    exclude_browser_time: Annotated[
        bool,
        typer.Option(help="Leave out browser editors (Chrome, Firefox, ...), as a leaderboard."),
    ] = False,
    as_of: Annotated[
        float | None,
        typer.Option(parser=instant, metavar="WHEN", help="The moment the streak is counted at."),
    ] = None,
    subject: Annotated[
        str | None, typer.Option(help="Whose heartbeats. The only stored subject when left out.")
    ] = None,
    limit: Annotated[int, typer.Option(min=1, help="Most recent days to show.")] = 30,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON, every day.")] = False,
    db: DbOption = DEFAULT_DB,
) -> None:
    """Credited time per local day and the current streak, as Hackatime counts them."""
    try:
        with open_readonly(db) as con:
            streak = build_streak(con, subject, tz, exclude_browser_time, as_of)
    except ValueError as error:
        fail(str(error))
    if as_json:
        typer.echo(json.dumps(_as_dict(streak), indent=2))
    else:
        _print(streak, limit)


def _print(streak: Streak, limit: int) -> None:
    console().print(plain(f"subject {streak.subject}, days in {streak.tz}"))
    shown = streak.days[-limit:][::-1]
    listing = table(None, "day", "heartbeats", "credited s", "counts")
    for day in shown:
        listing.add_row(
            plain(day.day),
            str(day.heartbeats),
            f"{day.credited_s:.3f}",
            "yes" if day.counts else "no",
        )
    console().print(listing)
    if len(streak.days) > limit:
        console().print(plain(f"{len(streak.days) - limit} older days, see --limit or --json."))
    console().print(plain(f"Streak as of {streak.today}: {streak.length} days."))
    console().print(plain(_rule()))


def _rule() -> str:
    return (
        f"A day counts when its gaps, capped at the Hackatime timeout and measured inside the day, "
        f"add up to {STREAK_DAY_SECONDS} s or more, to the nearest second. Browsing heartbeats and "
        f"heartbeats with no category are not looked at. The streak is the days in a row ending "
        f"today if it counts and yesterday if not, and at most {STREAK_MAX_DAYS}."
    )


def _as_dict(streak: Streak) -> dict:
    return {
        "subject": streak.subject,
        "tz": streak.tz,
        "as_of_day": str(streak.today),
        "streak": streak.length,
        "days": [
            {
                "day": str(day.day),
                "heartbeats": day.heartbeats,
                "credited_s": day.credited_s,
                "counts": day.counts,
            }
            for day in streak.days
        ],
    }
