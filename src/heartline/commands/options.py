from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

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


def instant(text: str) -> float:
    """Epoch seconds from a number, a date or an ISO 8601 date and time. No offset means UTC."""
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
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp()
