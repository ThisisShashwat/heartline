"""Output helpers shared by the commands: UTC times, Rich tables, JSON and user-facing errors."""

import json
import sys
import textwrap
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any, NoReturn
from zoneinfo import ZoneInfo

import typer
from pydantic import BaseModel
from pydantic_core import to_jsonable_python
from rich import box
from rich.console import Console, ConsoleOptions, RenderResult
from rich.segment import Segment
from rich.table import Table
from rich.text import Text

from heartline.report.format import visible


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
    """Text that is shown as it is. Rich would read `[x]` in a file name as markup otherwise, a
    control character of a name (`\\x1b[2J` clears the screen) is shown as its escape, and so is a
    character that stdout's encoding has no byte for (`\\U0001f680` on Windows, in a pipe), here and
    not when it is written, so that the table is laid out at the width of what is printed."""
    return Text("" if value is None else _encodable(visible(str(value))))


def _encodable(text: str) -> str:
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    return text.encode(encoding, "backslashreplace").decode(encoding)


# Wider than any cell: a table drawn this wide is cut nowhere.
WIDE = 1 << 20

# What Rich ends a cell with when it cuts one to fit the window.
ELLIPSIS = "…"

# The widest line of a note, so a wide window and the pages agree on where a sentence breaks.
NOTE_WIDTH = 100


class Listing(Table):
    """A table that never cuts a cell. Rich fits a table to the window by narrowing its widest
    columns, past the longest word in them, and ends the word with an ellipsis: at 80 columns
    `sessions` printed `2024…` for a time and `(0.8…` for a ratio. Here a table Rich would cut
    prints one block per row instead, each line a column's name and the whole value, and one that
    fits, or only wraps at spaces, is drawn as Rich draws it."""

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        drawn = list(super().__rich_console__(console, options))
        if self.row_count and self._was_cut(console, options, drawn):
            yield from self._records(console, options)
        else:
            yield from _trimmed(Segment.split_lines(drawn))

    def _was_cut(self, console: Console, options: ConsoleOptions, drawn: list[Segment]) -> bool:
        """Rich ends a cell it cut with an ellipsis, so a drawing with none was not cut, and only
        one with an ellipsis (a cut, or a value that has one) is compared with the table drawn at a
        width nothing can be cut at: wrapping a cell at a space moves characters, cutting one loses
        them."""
        if ELLIPSIS not in _text(drawn):
            return False
        wide = list(super().__rich_console__(console, options.update_width(WIDE)))
        box_lines = set(str(self.box.substitute(options, safe=False)))
        return _ink(drawn, box_lines) != _ink(wide, box_lines)

    def _records(self, console: Console, options: ConsoleOptions) -> RenderResult:
        if self.title:
            yield console.render_str(self.title)
        names = [column.header for column in self.columns]
        records = Table.grid(padding=(0, 2))
        records.add_column(no_wrap=True)
        records.add_column(overflow="fold")
        for values in zip(*(column.cells for column in self.columns), strict=True):
            for name, value in zip(names, values, strict=True):
                records.add_row(name, value)
            records.add_row("", "")
        yield from _trimmed(console.render_lines(records, options.update(height=None), pad=False))


def _text(segments: list[Segment]) -> str:
    return "".join(segment.text for segment in segments)


def _ink(segments: list[Segment], box_lines: set[str]) -> Counter:
    """The characters of a drawing other than spaces and the lines of its box."""
    return Counter(c for c in _text(segments) if not c.isspace() and c not in box_lines)


def _without_trailing_space(line: list[Segment]) -> list[Segment]:
    """Rich pads each cell of a grid to its column's width, and a table's title to the table's: a
    run of spaces at the end of every such line, which somebody who copies the output carries
    along."""
    while line and not line[-1].text.strip():
        line.pop()
    if line:
        line[-1] = Segment(line[-1].text.rstrip(), line[-1].style)
    return line


def _trimmed(lines: Iterable[list[Segment]]) -> RenderResult:
    """`lines` as segments, each line without the spaces at its end and ended with a line break."""
    for line in lines:
        yield from _without_trailing_space(line)
        yield Segment.line()


def table(title: str | None, *columns: str, nowrap: tuple[str, ...] = ()) -> Listing:
    """A table with square corners on every platform. Rich's default heavy-headed box is swapped for
    a square one on a legacy Windows console, so without `box.SQUARE` the same command drew
    different lines on Windows and on Linux or macOS, and the documentation showed only one.

    A column in `nowrap` is never wrapped at a space, so a time stays one piece (`2024-01-01` and
    `08:36:33Z` on two lines read as two things): when the window is too narrow for it, the table
    prints as blocks, as it does for a cell it would cut."""
    result = Listing(title=title, title_justify="left", box=box.SQUARE)
    for name in columns:
        result.add_column(name, no_wrap=name in nowrap)
    return result


class Terminal(Console):
    """The console of every command. Rich wraps a sentence at a space and leaves the space at the
    end of the line it broke (`... against wakatime (documented, ⏎900 s)`), which somebody who
    copies the output, or a script that compares lines, carries along. A `plain()` sentence is
    wrapped here, by `textwrap`, which drops the space; anything else (a table, a status) is
    Rich's."""

    def print(self, *objects: Any, **options: Any) -> None:
        if len(objects) == 1 and not options and _is_sentence(objects[0]):
            for line in _wrapped(objects[0].plain, self.width):
                super().print(Text(line), soft_wrap=True)
        else:
            super().print(*objects, **options)


def _is_sentence(value: object) -> bool:
    """A `plain()` text: Rich's `Text` with no style of its own, so that nothing is lost by
    wrapping its characters."""
    return isinstance(value, Text) and not value.spans and not value.style


def _wrapped(text: str, width: int) -> list[str]:
    """`text` wrapped at spaces to `width`: a line of its own for each line break in it, and none
    broken inside a word (a path longer than the window stays whole, the terminal wraps it)."""
    lines: list[str] = []
    for line in text.split("\n"):
        lines += textwrap.wrap(line, width, break_long_words=False, break_on_hyphens=False) or [""]
    return lines


def console(stderr: bool = False) -> Console:
    """Built on each call, so it writes to whatever stdout or stderr is current."""
    return Terminal(stderr=stderr)


def alert(text: str, err: bool = False, style: str | None = None) -> None:
    """A warning or an error as one line: the terminal wraps it, not Rich, so a script that reads it
    gets one line and the message, with none of the space that Rich leaves at the end of a line it
    wraps (`... pass one of: ⏎hackatime-api, ...`). `fail` prints its line the same way."""
    console(stderr=err).print(plain(text), style=style, soft_wrap=True)


def note(text: str) -> None:
    """A sentence under a table, wrapped here to the window and at most `NOTE_WIDTH` wide, not by
    Rich, which leaves a space at the end of a wrapped line. A note that the source broke into
    lines of its own width broke again in a narrow window, in the middle of a sentence."""
    width = min(console().width, NOTE_WIDTH)
    for line in textwrap.wrap(text, width, break_long_words=False, break_on_hyphens=False):
        console().print(plain(line))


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
