from datetime import datetime
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import typer

from heartline.durations.base import check_zone

DbOption = Annotated[
    Path,
    # No `envvar` here: HEARTLINE_DB is read by the root `--db`, which hands it down as a default,
    # so that an option given before the command beats the variable (see commands/globals.py).
    typer.Option("--db", help="DuckDB file to use.", show_default="./heartline.duckdb"),
]

JsonOption = Annotated[bool, typer.Option("--json", help="Print JSON instead of tables.")]

DEFAULT_DB = Path("heartline.duckdb")

NEVER = float("inf")

ScopeOption = Annotated[str, typer.Option(help="Which heartbeats count: all, coding_only, ...")]
SubjectOption = Annotated[
    str | None, typer.Option(help="Whose heartbeats. The only stored subject when left out.")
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

# The options of the two exports that redact (`privacy export`, `features export`).
RawOption = Annotated[
    bool,
    typer.Option(
        "--raw",
        help="Write the data as stored, identifiers included. Needs no salt. Never share the file.",
    ),
]
SubjectLabelOption = Annotated[
    str | None, typer.Option(help="Write this as the subject instead of its pseudonym.")
]
KeepBranchOption = Annotated[
    list[str] | None,
    typer.Option(
        "--keep-branch",
        help="A branch name to leave as it is, besides main, master, develop, dev and trunk. "
        "Repeatable.",
    ),
]
ShiftWeeksOption = Annotated[
    int,
    typer.Option(
        "--shift-weeks",
        help="Move every time by this many whole weeks (negative moves it back). The weekday and "
        "the gaps stay. The report says the times were shifted and not by how much.",
    ),
]
WholeSecondsOption = Annotated[
    bool,
    typer.Option("--whole-seconds", help="Cut every time to a whole second."),
]
SaltFileOption = Annotated[
    Path | None,
    typer.Option(
        "--salt-file",
        envvar="HEARTLINE_SALT_FILE",
        help="The salt file. heartline.salt beside the database when left out.",
        show_default=False,
    ),
]


def instant(text: str, tz: str = "UTC") -> float:
    """Epoch seconds from a number, a date or an ISO 8601 date and time.

    A date or a time with no offset is local time in `tz`, so `2023-11-15` is the midnight that
    starts that day there. Raises ValueError for a zone that does not exist, when one is needed.
    """
    try:
        return float(text)
    except ValueError:
        pass
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise typer.BadParameter(
            f"{text!r} is not a date (2024-01-05), an ISO 8601 time (2024-01-05T09:30) "
            "or epoch seconds"
        ) from None
    if moment.tzinfo is None:
        check_zone(tz)
        moment = moment.replace(tzinfo=ZoneInfo(tz))
    return moment.timestamp()


def window(since: str | None, until: str | None, tz: str) -> tuple[float, float] | None:
    """The `[since, until)` window in epoch seconds, open on the side that was left out."""
    if since is None and until is None:
        return None
    start = -NEVER if since is None else bound(since, tz, "--since")
    end = NEVER if until is None else bound(until, tz, "--until")
    return (start, end)


def bound(text: str, tz: str, option: str) -> float:
    """`instant`, with a bad value reported as a usage error that names `option`."""
    try:
        return instant(text, tz)
    except typer.BadParameter as error:
        raise typer.BadParameter(error.message, param_hint=option) from None
