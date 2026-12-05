"""How the report writes a number, a time or a count, in every rendering (backlog T070, T071).

The Markdown and the HTML both call these, so a figure is spelled the same in each and a test that
pulls the numbers out of both compares like with like.
"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

# The C0 and C1 controls and DEL, a tab included (Rich draws it as the next tab stop and the cell
# loses what follows it) but not a line break, which a sentence of the code has.
_CONTROL = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f]")


def visible(value: str) -> str:
    """`value` with each control character written as its escape (`\\x1b`). A terminal obeys such
    a character, so a project called `\\x1b[2J` clears the screen of the person who reads the
    table, and one with `\\x1b[5A` writes over the rows above it: names come from other people's
    data and are shown as text, never as instructions."""
    return _CONTROL.sub(lambda found: found.group().encode("unicode_escape").decode("ascii"), value)


def text(value: object) -> str:
    """Text from the data on one line: None is empty, runs of white space (a newline in a project
    name) become one space and a control character is shown as its escape."""
    return "" if value is None else visible(" ".join(str(value).split()))


def duration(seconds: float) -> str:
    whole = round(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    return f"{minutes}m {secs:02d}s" if minutes else f"{secs}s"


def share(value: float | None) -> str:
    return "" if value is None else f"{value * 100:.1f}%"


def edge(low: float | None, high: float | None) -> str:
    """A histogram bin by its edges: exclusive below, inclusive above."""
    if high is None:
        return f"over {low:g} s"
    return "0 s" if low is None else f"{low:g} to {high:g} s"


def count(n: int, noun: str) -> str:
    return f"{n:,} {noun}" + ("" if n == 1 else "s")


def moment(seconds: float, tz: str) -> str:
    return datetime.fromtimestamp(seconds, ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M:%S")


def day_of(seconds: float, tz: str) -> str:
    return datetime.fromtimestamp(seconds, ZoneInfo(tz)).strftime("%Y-%m-%d")
