from datetime import datetime
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import typer

from heartline.durations.base import check_zone

DbOption = Annotated[
    Path,
    typer.Option(
        "--db",
        envvar="HEARTLINE_DB",
        help="DuckDB file to use.",
        show_default="./heartline.duckdb",
    ),
]

DEFAULT_DB = Path("heartline.duckdb")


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
            f"{text!r} is not epoch seconds, a date or an ISO 8601 time"
        ) from None
    if moment.tzinfo is None:
        check_zone(tz)
        moment = moment.replace(tzinfo=ZoneInfo(tz))
    return moment.timestamp()
