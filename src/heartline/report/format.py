"""How the report writes a number, a time or a count, in every rendering (backlog T070, T071).

The Markdown and the HTML both call these, so a figure is spelled the same in each and a test that
pulls the numbers out of both compares like with like.
"""

from datetime import datetime
from zoneinfo import ZoneInfo


def text(value: object) -> str:
    """Text from the data on one line: None is empty and runs of white space (a newline in a
    project name) become one space."""
    return "" if value is None else " ".join(str(value).split())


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
