"""Output helpers shared by the commands: UTC times, Rich tables, JSON and user-facing errors."""

import json
from datetime import UTC, datetime
from typing import NoReturn
from zoneinfo import ZoneInfo

import typer
from pydantic import BaseModel
from pydantic_core import to_jsonable_python
from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text


def utc(seconds: float | None, milliseconds: bool = False) -> str:
    """Epoch seconds as `2023-11-14 22:13:20Z`, or an empty string for None."""
    if seconds is None:
        return ""
    moment = datetime.fromtimestamp(seconds, UTC)
    return moment.isoformat(" ", "milliseconds" if milliseconds else "seconds")[:-6] + "Z"


def local(seconds: float, tz: str) -> str:
    """Epoch seconds as `2023-11-15 03:43:20`, the wall clock in the zone `tz`. The caller says
    which zone it is."""
    return datetime.fromtimestamp(seconds, ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M:%S")


def span(low: float | None, high: float | None) -> str:
    return "" if low is None else f"{utc(low)} to {utc(high)}"


def plain(value: object) -> Text:
    """Text that is shown as it is. Rich would read `[x]` in a file name as markup otherwise."""
    return Text("" if value is None else str(value))


def table(title: str | None, *columns: str) -> Table:
    """A table with square corners on every platform. Rich's default heavy-headed box is swapped for
    a square one on a legacy Windows console, so without `box.SQUARE` the same command drew
    different lines on Windows and on Linux or macOS, and the documentation showed only one."""
    result = Table(title=title, title_justify="left", box=box.SQUARE)
    for name in columns:
        result.add_column(name)
    return result


def console(stderr: bool = False) -> Console:
    """Built on each call, so it writes to whatever stdout or stderr is current."""
    return Console(stderr=stderr)


def print_json(data: object) -> None:
    """`data` as indented JSON on stdout. What JSON has no type for (a path, a date) is its text."""
    typer.echo(json.dumps(data, indent=2, default=str))


def emit_json(model: type[BaseModel], data: dict, rows: str | None = None) -> None:
    """`data` printed as the JSON document `model` describes: checked against the model (a mapping
    that has drifted from it raises here, where it is printed), with the model's `schema` string
    as the first key and the numbers exactly as the library made them. A command whose output is a
    list gives it as `data` with `rows` naming the key it goes under: a list cannot carry a
    `schema` key, so it is wrapped (decisions.md, T090)."""
    document = to_jsonable_python({rows: data} if rows else data, fallback=str)
    model.model_validate(document)
    schema = model.model_fields["schema_"].default
    typer.echo(json.dumps({"schema": schema, **document}, indent=2))


def reason(error: BaseException) -> str:
    """The first line of an error's text, for a library whose message goes on for several lines
    (a JSON parser quotes the text around the error under it)."""
    lines = str(error).strip().splitlines()
    return lines[0].strip() if lines else type(error).__name__


def fail(message: str) -> NoReturn:
    typer.echo(f"error: {message}", err=True)
    raise typer.Exit(1)
