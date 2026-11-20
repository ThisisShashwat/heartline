"""The HTML rendering of the report (T071).

What is held here: the page is one file with nothing that runs and nothing that is fetched; a
string from the data is only ever text, whatever it contains (a Hypothesis property over the names
the report shows, with the tags that break a page among them); the outline, the figures and the
tables are what a screen reader needs; and the page says what the Markdown says, sentence by
sentence and cell by cell. The drawings themselves are in test_svg.py, and what a browser does with
the page is in test_browser.py.
"""

import copy
import json
import re
import time
from collections import Counter
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from heartline import __version__
from heartline.durations.base import EngineParams
from heartline.report.html import POLICY, render_html
from heartline.report.markdown import render_markdown
from heartline.report.model import Report, as_dict
from heartline.report.prose import redacted_banner
from report.building import beat, imported, report_of
from report.htmltree import parse, tables

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
HEADINGS = [
    *["Source", "Window", "Hours", "Days", "Projects", "Sessions", "Gaps", "Flags", "Rhythm"],
    "What this report cannot tell you",
]
HOSTILE = [
    "<script>alert(1)</script>",
    '"><img src=x onerror=alert(1)>',
    "</style><script>alert(1)</script>",
    "</td></tr></table><h1>x</h1>",
    "' onmouseover='alert(1)",
    "a|b",
    "&lt;b&gt; &amp; <b>",
    "line\nbreak\r\n",
]
FORBIDDEN_TAGS = {"script", "iframe", "object", "embed", "link", "img", "form", "base", "video"}
FORBIDDEN_ATTRS = {"src", "srcset", "data", "action", "formaction", "ping", "poster", "background"}


@pytest.fixture(scope="module")
def day_db(tmp_path_factory):
    rows = json.loads(DAY.read_text(encoding="utf-8"))
    return imported(tmp_path_factory.mktemp("html"), "day", rows)


@pytest.fixture(scope="module")
def day(day_db):
    return report_of(day_db, projects=("demo", "nope"))


@pytest.fixture(scope="module")
def page(day):
    return render_html(day)


@pytest.fixture(scope="module")
def hostile(tmp_path_factory):
    rows = [beat(1_700_000_000.0 + 30 * n, name, f"/{name}/f.py") for n, name in enumerate(HOSTILE)]
    return report_of(imported(tmp_path_factory.mktemp("hostile"), "hostile", rows))


def attribute_names(root):
    return {(n.tag, name) for n in root.walk() for name in n.attrs}


def test_the_page_runs_nothing_and_fetches_nothing(page, hostile):
    for text in (page, render_html(hostile)):
        root = parse(text)
        assert not {n.tag for n in root.walk()} & FORBIDDEN_TAGS
        for node in root.walk():
            for name, value in node.attrs.items():
                assert not name.startswith("on"), (node.tag, name)
                assert name not in FORBIDDEN_ATTRS, (node.tag, name)
                assert "http" not in (value or ""), (name, value)
                assert "//" not in (value or ""), (name, value)
                assert name != "href" or value.startswith("#"), value
        style = root.find("style")[0].text()
        for outside in ("url(", "@import", "http"):
            assert outside not in style


def test_a_policy_in_the_page_forbids_everything_but_its_own_style(page):
    metas = [n for n in parse(page).find("meta") if n.attrs.get("http-equiv")]
    assert [(m.attrs["http-equiv"], m.attrs["content"]) for m in metas] == [
        ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
    ]
    assert POLICY == "default-src 'none'; style-src 'unsafe-inline'"
    assert page.index("Content-Security-Policy") < page.index("<style>")


def test_names_that_would_break_a_page_stay_text(hostile):
    text = render_html(hostile)
    root = parse(text)
    assert not {n.tag for n in root.walk()} & FORBIDDEN_TAGS
    assert "<script" not in text
    assert "<img" not in text
    flat = root.text()
    for name in HOSTILE[:5]:
        assert name in flat, name
    assert "line break" in flat


NAMES = st.one_of(st.sampled_from(HOSTILE), st.text(max_size=40))
TEXT_KEYS = {"subject", "value", "reason", "project_before", "project_after", "detail"}
TEXT_KEYS |= {"explanation", "description", "caveat"}
LIST_KEYS = {"synthetic_notes", "named", "unmatched"}


def with_text(node, name):
    """The report's JSON with `name` in every place a string from the data can enter."""
    if isinstance(node, dict):
        return {
            key: name
            if key in TEXT_KEYS and isinstance(value, str)
            else [name for _ in value]
            if key in LIST_KEYS
            else with_text(value, name)
            for key, value in node.items()
        }
    return [with_text(v, name) for v in node] if isinstance(node, list) else node


@pytest.fixture(scope="module")
def decorated(day):
    """The day's report with an evidence row, a rejected reason and a note, so that every place a
    string can enter has an entry."""
    data = copy.deepcopy(as_dict(day))
    flag = data["flags"]["flags"][0]
    flag["evidence"] = [
        {"seq": 1, "start_time": 1.7e9, "end_time": 1.7e9 + 1, "value": 2.0, "detail": "x"}
    ]
    flag["evidence_count"] = 1
    data["source"]["rejects"] = [{"reason": "x", "rows": 3}]
    data["source"]["synthetic_notes"] = ["x"]
    return data


@given(name=NAMES)
@settings(max_examples=150, deadline=None)
def test_whatever_the_names_are_the_page_has_the_tags_and_attributes_of_its_template(
    decorated, name
):
    base = parse(render_html(Report.model_validate(decorated)))
    root = parse(render_html(Report.model_validate(with_text(decorated, name))))
    assert [n.tag for n in root.walk()] == [n.tag for n in base.walk()]
    assert attribute_names(root) == attribute_names(base)


def test_the_outline_is_one_h1_then_the_h2_of_each_section(page):
    root = parse(page)
    headings = [(n.tag, n.text()) for n in root.walk() if n.tag in {"h1", "h2", "h3", "h4"}]
    assert headings == [("h1", "Report for me"), *[("h2", name) for name in HEADINGS]]


def test_every_figure_has_a_title_a_description_and_its_data_in_a_details(page):
    figures = parse(page).find("figure")
    assert [f.find("svg")[0].children[0].attrs["id"] for f in figures] == [
        "hours-title",
        "gaps-title",
        "rhythm-title",
    ]
    for figure in figures:
        (svg,) = figure.find("svg")
        title, desc = svg.find("title")[0], svg.find("desc")[0]
        assert title.text()
        assert desc.text()
        assert svg.attrs["role"] == "img"
        assert svg.attrs["aria-labelledby"] == f"{title.attrs['id']} {desc.attrs['id']}"
        (details,) = figure.find("details")
        assert details.find("summary")
        assert details.find("table")
        assert figure.find("figcaption")[0].text()


def test_every_svg_in_the_page_is_inside_a_figure_with_a_twin(page):
    root = parse(page)
    inside = sum(len(f.find("svg")) for f in root.find("figure"))
    assert inside == len(root.find("svg")) == 3


def test_the_ids_are_unique_and_every_link_and_label_goes_somewhere(page):
    root = parse(page)
    ids = [n.attrs["id"] for n in root.walk() if "id" in n.attrs]
    assert len(ids) == len(set(ids))
    for node in root.walk():
        if node.tag == "a":
            assert node.attrs["href"].removeprefix("#") in ids
        for target in (node.attrs.get("aria-labelledby") or "").split():
            assert target in ids


def test_a_skip_link_comes_first_and_lands_on_the_main_part(page):
    root = parse(page)
    first = root.find("a")[0]
    assert (first.attrs["class"], first.attrs["href"]) == ("skip", "#main")
    assert root.find("main")[0].attrs["id"] == "main"
    assert [n.text() for n in root.find("nav")[0].find("a")] == HEADINGS


def test_the_page_names_its_language_its_title_and_its_width(page):
    root = parse(page)
    assert root.find("html")[0].attrs["lang"] == "en"
    assert root.find("title")[0].text() == "Report for me"
    names = {m.attrs.get("name"): m.attrs.get("content") for m in root.find("meta")}
    assert names["viewport"] == "width=device-width, initial-scale=1"
    assert names["color-scheme"] == "light dark"


def test_every_table_has_a_caption_header_cells_with_a_scope_and_whole_rows(page, hostile):
    for text in (page, render_html(hostile)):
        found = parse(text).find("table")
        assert len(found) >= 12
        for table in found:
            assert table.find("caption")[0].text()
            heads = table.find("th")
            assert heads
            assert all(th.attrs["scope"] == "col" for th in heads)
            for row in table.find("tbody")[0].find("tr"):
                assert len(row.find("td")) == len(heads)


def test_a_wide_table_scrolls_inside_a_region_that_the_keyboard_can_reach(page):
    root = parse(page)
    regions = [n for n in root.walk() if n.attrs.get("class") == "scroll"]
    assert len(regions) == len(root.find("table"))
    assert all(r.attrs["tabindex"] == "0" and r.attrs["aria-label"] for r in regions)


def test_numbers_are_right_aligned_and_words_are_not(page):
    first = parse(page).find("table")[0]
    assert [(th.text(), th.attrs.get("class")) for th in first.find("th")] == [
        ("format", None),
        ("heartbeats", "num"),
    ]


def test_the_same_data_gives_the_same_bytes_whatever_the_clock_says(day, page, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 4_000_000_000.0)
    assert render_html(day) == page
    assert __version__ not in page
    assert "duckdb" not in page.lower()


def test_a_raw_report_opens_with_a_note_and_a_redacted_one_does_not(day):
    raw, redacted = parse(render_html(day)), parse(render_html(day, None))
    banners = [n for n in raw.walk() if n.attrs.get("class") == "banner"]
    assert [b.attrs["role"] for b in banners] == ["note"]
    assert banners[0].text().startswith("Raw report. It names the projects")
    assert not [n for n in redacted.walk() if n.attrs.get("class") == "banner"]


def test_a_redacted_report_opens_with_its_own_note_in_place_of_the_raw_one(day):
    banner = redacted_banner("0a1b2c3d", {"main"}, False, True, False)
    root = parse(render_html(day, banner))
    notes = [n for n in root.walk() if n.attrs.get("class") == "banner"]
    assert [n.attrs["role"] for n in notes] == ["note"]
    assert notes[0].text().startswith("Redacted report. Project, file, branch and machine names")
    assert "salt 0a1b2c3d, which is the salt's id and not the salt" in notes[0].text()
    assert "Raw report" not in "".join(n.text() for n in root.walk())


@given(branch=NAMES)
@settings(max_examples=100, deadline=None)
def test_whatever_a_kept_branch_is_called_the_redacted_note_adds_no_tag_or_attribute(day, branch):
    base = parse(render_html(day, redacted_banner("0a1b2c3d", {"main"}, False, False, False)))
    root = parse(render_html(day, redacted_banner("0a1b2c3d", {branch}, False, False, False)))
    assert [n.tag for n in root.walk()] == [n.tag for n in base.walk()]
    assert attribute_names(root) == attribute_names(base)


def test_a_report_about_generated_data_says_so_in_a_second_note(decorated):
    data = copy.deepcopy(decorated)
    data["source"]["synthetic"] = True
    root = parse(render_html(Report.model_validate(data)))
    notes = [n.text() for n in root.walk() if n.attrs.get("class") == "banner"]
    assert notes[1] == "Generated data. Nothing in this report is a person's time."


def test_a_window_with_nothing_in_it_has_every_section_and_no_figure(day_db):
    window = (1_800_000_000.0, float("inf"))
    root = parse(render_html(report_of(day_db, EngineParams(window=window))))
    assert [n.text() for n in root.find("h2")] == HEADINGS
    assert root.find("figure") == []
    assert root.find("svg") == []


# The Markdown and the HTML say the same: sentence for sentence, cell for cell, number for number.


def unescape(markdown: str) -> str:
    """Markdown text as plain text: a backslash escape gives its character, a code fence goes."""
    return " ".join(re.sub(r"\\([\\`*_\[\]<>|&])|`", lambda m: m.group(1) or "", markdown).split())


def markdown_tables(markdown: str):
    found, current = [], None
    for line in markdown.splitlines():
        if not line.startswith("|"):
            current = None
            continue
        cells = [unescape(c) for c in re.split(r"(?<!\\)\|", line)[1:-1]]
        if current is None:
            current = ([c.strip() for c in cells], [])
            found.append(current)
        elif not set("".join(cells)) <= {"-"}:
            current[1].append(cells)
    return found


def in_order(wanted, found) -> bool:
    remaining = iter(found)
    return all(item in remaining for item in wanted)


@pytest.fixture(scope="module", params=["day", "hostile"])
def both(request, day, hostile):
    report = {"day": day, "hostile": hostile}[request.param]
    return render_markdown(report), parse(render_html(report))


def test_every_markdown_table_is_a_table_of_the_page_cell_for_cell(both):
    markdown, root = both
    wanted = markdown_tables(markdown)
    assert len(wanted) >= 12
    assert in_order(wanted, tables(root))


def test_every_markdown_sentence_is_a_sentence_of_the_page(both):
    markdown, root = both
    blocks = markdown.split("\n\n")
    sentences = [unescape(b) for b in blocks if not b.startswith(("#", "|", ">", "- "))]
    lines = [line for b in blocks for line in b.split("\n")]
    bullets = [unescape(line[2:]) for line in lines if line.startswith("- ")]
    assert len(sentences) >= 20
    assert in_order(sentences, [p.text() for p in root.find("p")])
    assert in_order(bullets, [li.text() for li in root.find("li")])


NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def test_every_number_in_the_markdown_is_in_the_page_as_often(both):
    markdown, root = both
    for node in root.find("style"):
        node.children.clear()
    in_markdown = Counter(NUMBER.findall(unescape(markdown)))
    in_page = Counter(number for piece in root.strings() for number in NUMBER.findall(piece))
    assert in_markdown
    assert not in_markdown - in_page


def test_a_project_named_first_and_one_with_no_heartbeat_are_said_so_in_the_page(day):
    root = parse(render_html(day))
    flat = [p.text() for p in root.find("p")]
    assert "Named first: demo, nope." in flat
    assert "No heartbeat has: nope." in flat
    assert any(p.endswith("No heartbeat has nope.") for p in flat)
