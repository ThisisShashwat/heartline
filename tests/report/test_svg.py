"""The three drawings of the HTML report (T071), on the synthetic day and on cells made by hand.

The synthetic day (docs/examples) has Hackatime credit 750 s and lose 12,900 s, WakaTime 1,650 and
12,000, Wakapi 450 and 13,200: each engine looks at 13,650 s of gaps (test_hours.py, durations.md).
Its ten gaps fall in five lengths: 5 of 15 to 30 s, 1 of 120 to 300, 2 of 300 to 600, 1 of 900 to
1,800 and 1 of 3,600 to 10,800 s. Credited time sits in two hours of 2023-11-14, 09:00 (600 s) and
12:00 (150 s). The figures are drawn in a box 360 units wide (`svg.W`).
"""

import copy
import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from heartline.report.model import Report, as_dict
from heartline.report.prose import gap_bins
from heartline.report.svg import INDENT, day_hour_grid, engine_bars, gap_histogram, heat_step
from report.building import imported, report_of
from report.htmltree import Node, parse

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
PATH = re.compile(r"^M([\d.]+),([\d.]+)h([\d.]+)")
SHADES = {"h1", "h2", "h3", "h4", "h5"}


@pytest.fixture(scope="module")
def day(tmp_path_factory):
    rows = json.loads(DAY.read_text(encoding="utf-8"))
    return report_of(imported(tmp_path_factory.mktemp("svg"), "day", rows))


def with_cells(day, cells):
    data = copy.deepcopy(as_dict(day))
    data["rhythm"]["cells"] = [{"day": d, "hour": h, "credited_s": s} for d, h, s in cells]
    return Report.model_validate(data)


def svg_of(figure) -> Node:
    return parse(figure.svg).find("svg")[0]


def marks(svg: Node, cls: str):
    return [n for n in svg.walk() if n.attrs.get("class") == cls]


def labels(svg: Node):
    return [(n.text(), float(n.attrs["x"]), float(n.attrs["y"])) for n in marks(svg, "lab")]


def bar(node: Node) -> tuple[float, float, float]:
    """The start, the row and the length of a bar drawn as a path: a rounded end is an arc of 3
    units after the straight part."""
    x, y, straight = PATH.match(node.attrs["d"]).groups()
    return float(x), float(y), round(float(straight) + (3 if "a3,3" in node.attrs["d"] else 0), 1)


def test_each_engine_has_a_bar_of_credit_then_a_bar_of_loss_on_one_scale(day):
    svg = svg_of(engine_bars(day))
    # room is 360 - 8 - 2 = 350 units for 13,650 s: hackatime credits 350 * 750 / 13650 = 19.2
    # units and loses 350 * 12900 / 13650 = 330.8, which starts 2 units after the credit;
    # wakatime 42.3 and 307.7; wakapi 11.5 and 338.5. Rows are 44 apart from y = 6, bars 20 below.
    credited = [bar(n) for n in marks(svg, "s1") if n.tag == "path"]
    lost = [bar(n) for n in marks(svg, "s2") if n.tag == "path"]
    assert credited == [(0.0, 26.0, 19.2), (0.0, 70.0, 42.3), (0.0, 114.0, 11.5)]
    assert lost == [(21.2, 26.0, 330.8), (44.3, 70.0, 307.7), (13.5, 114.0, 338.5)]
    assert marks(svg, "s2")[0].attrs["d"] == (
        "M21.2,26h327.8a3,3 0 0 1 3,3v8a3,3 0 0 1 -3,3h-327.8z"
    )
    assert marks(svg, "s1")[0].attrs["d"] == "M0,26h19.2v14h-19.2z"  # square: the loss follows it


def test_bars_that_look_at_the_same_gaps_end_at_the_same_place(day):
    svg = svg_of(engine_bars(day))
    losses = [bar(n) for n in marks(svg, "s2") if n.tag == "path"]
    assert [round(x + length, 1) for x, _, length in losses] == [352.0, 352.0, 352.0]


def test_the_values_are_written_beside_each_bar_and_the_key_names_both_colours(day):
    svg = svg_of(engine_bars(day))
    assert [t for t, _, _ in labels(svg)] == [
        "12m 30s credited, 3h 35m 00s lost",
        "27m 30s credited, 3h 20m 00s lost",
        "7m 30s credited, 3h 40m 00s lost",
        "credited",
        "lost: gaps the engine does not credit",
    ]
    assert [n.text() for n in marks(svg, "lab name")] == ["hackatime", "wakatime", "wakapi"]


def test_an_engine_that_credits_everything_has_no_bar_of_loss(day):
    data = copy.deepcopy(as_dict(day))
    for engine in data["hours"]["engines"]:
        engine["total"]["lost_s"] = 0.0
    svg = svg_of(engine_bars(Report.model_validate(data)))
    assert marks(svg, "s2")[0].tag == "rect"  # only the key's swatch
    assert len([n for n in marks(svg, "s1") if n.tag == "path"]) == 3
    assert marks(svg, "s1")[0].attrs["d"].count("a3,3") == 2  # rounded at its end


def test_the_engine_figure_describes_each_engine_and_its_twin_has_the_same_figures(day):
    figure = engine_bars(day)
    desc = svg_of(figure).find("desc")[0].text()
    assert "hackatime credits 12m 30s and loses 3h 35m 00s; wakatime credits 27m 30s" in desc
    assert figure.twin.rows == (
        ("hackatime", "12m 30s", "3h 35m 00s"),
        ("wakatime", "27m 30s", "3h 20m 00s"),
        ("wakapi", "7m 30s", "3h 40m 00s"),
    )


def test_the_histogram_has_a_bar_for_each_length_that_has_gaps_as_long_as_their_number(day):
    figure = gap_histogram(day)
    svg = svg_of(figure)
    # 5 gaps fill the 190 units of room, so 1 gap is 38 and 2 are 76. The bin of 15 to 30 s is
    # the fifth of 14, in the row at y = 6 + 4 * 20 = 86 with its bar 3 below, from x = 98.
    bars = [bar(n) for n in marks(svg, "s1")]
    assert bars == [
        (98.0, 89.0, 190.0),  # 15 to 30 s
        (98.0, 149.0, 38.0),  # 120 to 300 s
        (98.0, 169.0, 76.0),  # 300 to 600 s
        (98.0, 209.0, 38.0),  # 900 to 1800 s
        (98.0, 249.0, 38.0),  # 3600 to 10800 s
    ]
    assert marks(svg, "s1")[0].attrs["d"] == "M98,89h187a3,3 0 0 1 3,3v8a3,3 0 0 1 -3,3h-187z"


def test_the_histogram_writes_each_count_after_its_bar_and_zero_where_there_is_none(day):
    svg = svg_of(gap_histogram(day))
    written = labels(svg)
    assert [t for t, _, _ in written[:3]] == ["0 s", "0", "0 to 1 s"]
    fifth = written[8:10]  # "15 to 30 s" and its count, after the bar: 98 + 190 + 6
    assert fifth == [("15 to 30 s", float(INDENT), 99.0), ("5", 294.0, 99.0)]  # names start in
    assert len(written) == 28  # 14 lengths, each a name and a count


def test_the_histogram_is_described_and_its_twin_is_the_markdown_table(day):
    figure = gap_histogram(day)
    desc = svg_of(figure).find("desc")[0].text()
    assert (
        "There are 10 gaps in 14 lengths. The most common length is 15 to 30 s, with 5 gaps."
        in desc
    )
    assert figure.twin == gap_bins(day)


@pytest.mark.parametrize(
    ("seconds", "step"),
    [
        (0.1, 1),
        (719.99, 1),
        (720, 2),  # a step includes its lower bound
        (1439.9, 2),
        (1440, 3),
        (2159.9, 3),
        (2160, 4),
        (2880, 5),
        (3599.9, 5),
        (3600, 5),
        (7200, 5),
    ],
)
def test_a_cell_is_shaded_by_the_fifth_of_an_hour_it_reaches(seconds, step):
    assert heat_step(seconds) == step


def test_the_grid_of_one_day_has_a_cell_in_each_hour_that_earned_time(day):
    svg = svg_of(day_hour_grid(day))
    # one day is one column, 28 wide with 1 left between cells; 09:00 and 12:00 are the 10th
    # and 13th rows of 8 from y = 6, so y = 78 and 102, and both are less than a fifth of an hour
    shaded = [
        n for n in svg.find("rect") if n.attrs["class"] in SHADES and float(n.attrs["y"]) < 200
    ]
    assert [tuple(n.attrs[k] for k in ("class", "x", "y", "width")) for n in shaded] == [
        ("h1", "28", "78", "27"),
        ("h1", "28", "102", "27"),
    ]


def test_a_day_with_nothing_is_an_empty_column_and_the_shades_follow_the_time(day):
    report = with_cells(
        day,
        [
            *[("2023-11-14", 9, 3600.0), ("2023-11-14", 10, 720.0), ("2023-11-14", 11, 719.9)],
            ("2023-11-17", 0, 1.0),
        ],
    )
    svg = svg_of(day_hour_grid(report))
    cells = {
        (float(n.attrs["x"]), float(n.attrs["y"])): n.attrs["class"]
        for n in svg.find("rect")
        if n.attrs["class"] in SHADES and float(n.attrs["y"]) < 200
    }
    # four columns of 28 from x = 28: the 17th is the fourth, at 28 + 3 * 28 = 112
    assert cells == {
        (28.0, 78.0): "h5",
        (28.0, 86.0): "h2",
        (28.0, 94.0): "h1",
        (112.0, 6.0): "h1",
    }
    track = marks(svg, "track")[0]
    assert (track.attrs["x"], track.attrs["width"], track.attrs["height"]) == ("28", "112", "192")
    # a label every two columns, so that two dates never overlap
    assert [t for t, _, _ in labels(svg) if "-" in t and len(t) == 5] == ["11-14", "11-16"]


def test_the_grid_draws_the_last_120_days_and_says_how_many_there_are(day):
    first = date(2024, 1, 1)
    cells = [((first + timedelta(days=n)).isoformat(), 0, 60.0) for n in range(130)]
    figure = day_hour_grid(with_cells(day, cells))
    svg = svg_of(figure)
    drawn = [n for n in svg.find("rect") if n.attrs["class"] == "h1" and float(n.attrs["y"]) < 20]
    assert len(drawn) == 120
    desc = svg.find("desc")[0].text()
    assert "It shows the last 120 of 130 days." in desc
    assert "from 2024-01-11 to 2024-05-09" in desc  # days 11 to 130 of a year that began on 1 Jan
    assert len(figure.twin.rows) == 130  # the table beside it has them all
    for text, x, _ in labels(svg):
        assert x + 32 <= 360 or not re.fullmatch(r"\d\d-\d\d", text), (text, x)


def test_the_grid_is_described_with_its_busiest_hour_and_its_twin_lists_every_cell(day):
    figure = day_hour_grid(day)
    desc = svg_of(figure).find("desc")[0].text()
    assert "from 2023-11-14 to 2023-11-14" in desc
    assert "Hours with credited time: 2; the most is 10m 00s, on 2023-11-14 at 09:00." in desc
    assert figure.twin.rows == (
        ("2023-11-14", "09:00", "10m 00s"),
        ("2023-11-14", "12:00", "2m 30s"),
    )


def test_a_figure_with_nothing_to_draw_is_none(day):
    assert day_hour_grid(with_cells(day, [])) is None
    data = copy.deepcopy(as_dict(day))
    data["gaps"]["gaps"] = 0
    assert gap_histogram(Report.model_validate(data)) is None
    for engine in data["hours"]["engines"]:
        engine["total"].update(credited_s=0.0, lost_s=0.0)
    assert engine_bars(Report.model_validate(data)) is None
