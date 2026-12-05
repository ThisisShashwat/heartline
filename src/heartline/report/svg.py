"""The three figures of the HTML report as inline SVG (backlog T071).

Each is a `Figure`: the `<svg>` with a title and a description for a screen reader, the table of
its data (the HTML keeps it in a `<details>` beside the picture) and a caption. The drawing has no
script and no reference to anything outside the file. Colours are classes that the page's style
block defines for both themes (`style.py`), text is `lab` in the secondary ink, and marks are
thin, with a 2 unit surface gap between the segments of a bar.

Every figure is drawn in a box `W` units wide that the page scales to the width it has, so the
text stays about the size of the page's own on a phone.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil

from heartline.report.document import Table
from heartline.report.format import count, duration, edge
from heartline.report.markup import el, esc
from heartline.report.model import Report
from heartline.report.prose import gap_bins

W = 360
GAP = 2  # between the two segments of a bar
HOUR_S = 3600
HEAT_STEPS = 5  # the classes `h1` to `h5`, each a fifth of an hour
GRID_DAYS = 120  # the most recent days the grid draws; the table beside it has them all
CELL_H = 8
DATE_W = 32  # the width of a `MM-DD` label
# A label at either edge is set this far in. A glyph reaches past its origin by a fraction of a unit
# that depends on the font (a bold "w" to the left, the last letter of a right-aligned label to the
# right), the page's font is whatever `system-ui` is on the reader's machine, and text drawn right
# at the edge is clipped by the drawing's box. Measured with Chromium on Windows the overshoot was
# 0.3 units and on GitHub's Linux runners it was more than 0.5.
INDENT = 2
LEFT = 28  # room for the hour labels
TOP = 6


@dataclass(frozen=True)
class Figure:
    key: str  # a fixed word that makes the ids of the title and the description
    svg: str
    twin: Table  # the data of the picture
    caption: str


def engine_bars(report: Report) -> Figure | None:
    """One bar per engine: the time it credits and then the time of gaps it does not, all on one
    scale, so a longer bar is more time. None when no engine has either."""
    engines = report.hours.engines
    top = max((e.total.credited_s + e.total.lost_s for e in engines), default=0)
    if top <= 0:
        return None
    room = W - 8 - GAP
    pitch = 44
    parts = []
    for i, e in enumerate(engines):
        y = TOP + i * pitch
        credited, lost = e.total.credited_s, e.total.lost_s
        sides = f"{duration(credited)} credited, {duration(lost)} lost"
        parts += [
            _label(INDENT, y + 12, e.engine, "lab name"),
            _label(W - INDENT, y + 12, sides, "lab", "end"),
        ]
        first = room * credited / top
        parts += _bar(0, y + 20, first, 14, "s1", round_end=lost <= 0)
        parts += _bar(first + GAP if credited > 0 else 0, y + 20, room * lost / top, 14, "s2")
    legend = TOP + len(engines) * pitch + 4
    parts += _key(legend, [("s1", "credited"), ("s2", "lost: gaps the engine does not credit")])
    said = "; ".join(
        f"{e.engine} credits {duration(e.total.credited_s)} and loses {duration(e.total.lost_s)}"
        for e in engines
    )
    rows = tuple(
        (e.engine, duration(e.total.credited_s), duration(e.total.lost_s)) for e in engines
    )
    return Figure(
        "hours",
        _svg(
            "hours",
            "Time each engine credits and loses",
            f"One bar for each engine, all on one scale, split into the time it credits and the "
            f"time of gaps it does not credit. {said}.",
            legend + 20,
            parts,
        ),
        Table("Credited and lost time by engine", ("engine", "credited", "lost"), rows),
        "One bar for each engine: the time it credits, then the time of gaps it does not. "
        "The bars share one scale.",
    )


def gap_histogram(report: Report) -> Figure | None:
    """A bar for each length of gap, by how many gaps there are. None when there are no gaps."""
    g = report.gaps
    if not g.gaps:
        return None
    top = max(b.gaps for b in g.bins)
    pitch, bar_x, room = 20, 98, 190
    parts = [el("path", d=f"M{bar_x},{TOP}v{pitch * len(g.bins)}", class_="axis")]
    for i, b in enumerate(g.bins):
        y = TOP + i * pitch
        width = room * b.gaps / top
        parts.append(_label(INDENT, y + 13, edge(b.low_s, b.high_s)))
        parts += _bar(bar_x, y + 3, width, 14, "s1")
        parts.append(_label(bar_x + max(width, 0) + 6, y + 13, f"{b.gaps:,}"))
    commonest = next((b for b in g.bins if b.gaps == top), None)
    said = ""
    if commonest is not None:
        length = edge(commonest.low_s, commonest.high_s)
        said = f" The most common length is {length}, with {count(commonest.gaps, 'gap')}."
    return Figure(
        "gaps",
        _svg(
            "gaps",
            "Gaps between heartbeats, by length",
            f"A horizontal bar for each length of gap, as long as the number of gaps of that "
            f"length. There are {count(g.gaps, 'gap')} in {len(g.bins)} lengths.{said}",
            TOP + pitch * len(g.bins) + 4,
            parts,
        ),
        gap_bins(report),
        "Each bar is the number of gaps of that length. The table has their time and share.",
    )


def day_hour_grid(report: Report) -> Figure | None:
    """A column for each day and a row for each hour of the day, darker for more credited time.
    None when no time was credited."""
    r = report.rhythm
    if not r.cells:
        return None
    cells = {(c.day, c.hour): c.credited_s for c in r.cells}
    calendar = _calendar(min(day for day, _ in cells), max(day for day, _ in cells))
    shown = calendar[-GRID_DAYS:]
    column = {d: i for i, d in enumerate(shown)}
    width = min(28.0, (W - LEFT - 4) / len(shown))
    gap = 1 if width >= 5 else 0
    plot = CELL_H * 24
    parts = [
        el("rect", x=_f(LEFT), y=TOP, width=_f(width * len(shown)), height=plot, class_="track")
    ]
    drawn = {key: seconds for key, seconds in cells.items() if key[0] in column}
    for (d, hour), seconds in sorted(drawn.items()):
        step = heat_step(seconds)
        parts.append(
            el(
                "rect",
                x=_f(LEFT + column[d] * width),
                y=TOP + hour * CELL_H,
                width=_f(max(width - gap, 1)),
                height=CELL_H - 1,
                class_=f"h{step}",
            )
        )
    parts += [
        _label(LEFT - 4, TOP + h * CELL_H + CELL_H - 1, f"{h:02d}", "lab", "end")
        for h in range(0, 24, 3)
    ]
    every = max(1, ceil((DATE_W + 4) / width))
    parts += [
        _label(LEFT + i * width, TOP + plot + 12, shown[i][5:])
        for i in range(0, len(shown), every)
        if LEFT + i * width + DATE_W <= W  # a label that would run off the drawing is left out
    ]
    parts += _scale(TOP + plot + 24)
    peak = max(sorted(drawn), key=lambda key: drawn[key])
    capped = (
        ""
        if len(shown) == len(calendar)
        else f" It shows the last {len(shown)} of {len(calendar)} days."
    )
    desc = (
        f"A grid with a column for each day, from {shown[0]} to {shown[-1]}, and a row for each "
        f"hour of the day in {r.tz}. A darker cell is more credited time in that hour, up to an "
        f"hour. Hours with credited time: {len(drawn):,}; the most is {duration(drawn[peak])}, "
        f"on {peak[0]} at {peak[1]:02d}:00.{capped}"
    )
    rows = tuple((d, f"{h:02d}:00", duration(s)) for (d, h), s in sorted(cells.items()))
    return Figure(
        "rhythm",
        _svg("rhythm", "Credited time by day and hour of the day", desc, TOP + plot + 54, parts),
        Table("Credited time by local day and hour", ("day", "hour", "credited"), rows),
        f"Days run left to right and hours of the day top to bottom, in {r.tz}.{capped}",
    )


def heat_step(seconds: float) -> int:
    """The shade, 1 to 5, of a cell that earned `seconds` in an hour: each step is a fifth of the
    hour, a step includes its lower bound, and the full hour (and anything above) is the last."""
    return min(int(seconds / (HOUR_S / HEAT_STEPS)), HEAT_STEPS - 1) + 1


def _svg(key: str, title: str, desc: str, height: float, parts: list[str]) -> str:
    ids = f"{key}-title {key}-desc"
    return el(
        "svg",
        el("title", esc(title), id=f"{key}-title"),
        el("desc", esc(desc), id=f"{key}-desc"),
        *parts,
        viewBox=f"0 0 {W} {_f(height)}",
        role="img",
        aria_labelledby=ids,
        class_="figure",
    )


def _label(x: float, y: float, content: object, cls: str = "lab", anchor: str | None = None) -> str:
    return el("text", esc(content), x=_f(x), y=_f(y), class_=cls, text_anchor=anchor)


def _bar(
    x: float, y: float, width: float, height: float, cls: str, round_end: bool = True
) -> list[str]:
    """A bar that grows from `x`, square at its start and rounded at its end. Nothing when it is
    empty; a bar of any size at all is at least a unit wide, so it can be seen."""
    if width <= 0:
        return []
    width, r = max(width, 1.0), 3.0
    if round_end and width > r:
        d = (
            f"M{_f(x)},{_f(y)}h{_f(width - r)}a{r:g},{r:g} 0 0 1 {r:g},{r:g}v{_f(height - 2 * r)}"
            f"a{r:g},{r:g} 0 0 1 {-r:g},{r:g}h{_f(-(width - r))}z"
        )
    else:
        d = f"M{_f(x)},{_f(y)}h{_f(width)}v{_f(height)}h{_f(-width)}z"
    return [el("path", d=d, class_=cls)]


def _key(y: float, entries: list[tuple[str, str]]) -> list[str]:
    parts, x = [], 0.0
    for cls, words in entries:
        parts += [el("rect", x=_f(x), y=_f(y), width=10, height=10, class_=cls)]
        parts.append(_label(x + 14, y + 9, words))
        x += 14 + 6.2 * len(words) + 14
    return parts


def _scale(y: float) -> list[str]:
    """The legend of the grid: five steps, each labelled with the most minutes it stands for."""
    parts = [_label(INDENT, y + 8, "minutes credited in the hour, up to:")]
    for i in range(HEAT_STEPS):
        x = i * 44
        parts.append(el("rect", x=x, y=y + 14, width=10, height=10, class_=f"h{i + 1}"))
        parts.append(_label(x + 14, y + 23, f"{(i + 1) * 60 // HEAT_STEPS}"))
    return parts


def _calendar(first: str, last: str) -> list[str]:
    """Every day from `first` to `last`, so a day with nothing is an empty column."""
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    return [(start + timedelta(days=n)).isoformat() for n in range((end - start).days + 1)]


def _f(value: float) -> str:
    """A coordinate to one decimal place, with no trailing zero."""
    return f"{value:.1f}".removesuffix(".0")
