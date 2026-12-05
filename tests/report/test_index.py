"""The index of a folder of reports (T081): its document and the two pages made from it.

Held here: the rows and the links (three subjects worked out by hand), the escaping and the
"nothing runs and nothing is fetched" tests of the report's own page (T071) run on the index, that a
name from the data stays text whatever it contains, and that the index and each subject's report
give the same numbers for what they share.

The hand-made table has `ann` (30 heartbeats on 2 days, 5 sessions; Hackatime credit 5,400 s,
WakaTime 7,200 s, Wakapi 3,725 s; 2 sessions with evidence of `late_arrival`), `bob` (10 heartbeats,
1 day, 1 session, 90 s, 90 s and 90 s; no evidence) and `cy` (no heartbeats in the window: zeros).
"""

import math
import re

import pytest
from hypothesis import given

from budget import examples
from heartline.cohort.columns import (
    cohort_columns,
    credited_name,
    flag_sessions_name,
)
from heartline.cohort.table import CohortTable, build_cohort_table
from heartline.durations.base import EngineParams
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags
from heartline.report.build import build_report
from heartline.report.document import Link, Table
from heartline.report.format import duration
from heartline.report.html import POLICY
from heartline.report.html import render_document as html_page
from heartline.report.index import index_document
from heartline.report.markdown import render_document as markdown_page
from heartline.report.prose import GROUPS, RAW, SYNTHETIC
from heartline.report.slugs import file_stems
from heartline.store.connect import connect
from report.hostile import HOSTILE, NAMES
from report.htmltree import parse
from synthetic_cohort import SUBJECTS, import_synthetic

FLAGS = all_flags()
COLUMNS = cohort_columns([], FLAGS)
NAMES_OF_COLUMNS = [c.name for c in COLUMNS]
FORBIDDEN_TAGS = {"script", "iframe", "object", "embed", "link", "img", "form", "base", "video"}
FORBIDDEN_ATTRS = {"src", "srcset", "data", "action", "formaction", "ping", "poster", "background"}
SAFE_LINK = re.compile(r"report-[a-z0-9]+(-[a-z0-9]+)*\.(html|md)")
LATE = "late_arrival"


def row(subject, label, heartbeats, days, sessions, credits, late=0):
    values = dict.fromkeys(NAMES_OF_COLUMNS, 0)
    values |= {"subject": subject, "label": label, "heartbeats": heartbeats}
    values |= {"active_days": days, "sessions": sessions, flag_sessions_name(LATE): late}
    for engine, seconds in zip(("hackatime", "wakatime", "wakapi"), credits, strict=True):
        values[credited_name(engine)] = seconds
    return tuple(values[name] for name in NAMES_OF_COLUMNS)


ROWS = (
    row("ann", "human", 30, 2, 5, (5400.0, 7200.0, 3725.0), late=2),
    row("bob", None, 10, 1, 1, (90.0, 90.0, 90.0)),
    row("cy", "human", 0, 0, 0, (0.0, 0.0, 0.0)),
)


def made(rows=ROWS, **options) -> CohortTable:
    return CohortTable(tuple(COLUMNS), tuple(rows), EngineParams(**options), 900.0, "x")


def document(table=None, suffix=".html", sort=None, banners=(RAW,)):
    table = table or made()
    stems = file_stems(r[0] for r in table.rows)
    return index_document(table, FLAGS, stems, suffix, sort, banners), stems


def the_table(doc) -> Table:
    (found,) = [b for b in doc.sections[0].blocks if isinstance(b, Table)]
    return found


def test_the_title_and_the_summary_say_what_the_index_is():
    doc, _ = document()
    assert doc.title == "Reports for 3 subjects"
    (summary,) = doc.summary
    assert summary.startswith("3 subjects, in name order. A session ends after 900 s without ")
    assert "Days are in UTC, scope all." in summary
    assert summary.endswith(NOT_A_VERDICT)


def test_one_subject_is_not_plural():
    doc, _ = document(made(ROWS[:1]))
    assert doc.title == "Reports for 1 subject"


def test_the_order_is_named_in_the_summary():
    assert "by late_arrival, the most first." in document(sort=LATE)[0].summary[0]
    assert "by label, a subject without one last." in document(sort="label")[0].summary[0]
    assert "in name order." in document(sort="subject")[0].summary[0]


@pytest.mark.parametrize(
    ("window", "said"),
    [
        ((1_700_000_000.0, math.inf), "window 2023-11-15 03:43:20 to open."),
        ((-math.inf, 1_700_000_000.0), "window open to 2023-11-15 03:43:20."),
        ((1_700_000_000.0, 1_700_086_400.0), "window 2023-11-15 03:43:20 to 2023-11-16 03:43:20."),
    ],
)
def test_a_window_is_in_the_summary_with_an_open_end_as_open(window, said):
    """The engines' parameters hold `-inf` or `inf` for the end a command was not given. `--since`
    alone crashed `report --all` here, because this test used `None`, which nothing passes."""
    doc, _ = document(made(window=window, tz="Asia/Kolkata"))
    assert f"Days are in Asia/Kolkata, scope all, {said}" in doc.summary[0]


def test_a_row_has_a_link_the_facts_the_credits_and_the_sessions_of_each_flag():
    doc, stems = document()
    shown = the_table(doc)
    assert shown.header[:8] == (
        "subject",
        "label",
        "heartbeats",
        "active days",
        "sessions",
        "hackatime credit",
        "wakatime credit",
        "wakapi credit",
    )
    assert shown.header[8:] == tuple(flag.id for flag in FLAGS)
    ann, bob, cy = shown.rows
    assert ann[:8] == (
        Link("ann", "report-ann.html"),
        "human",
        30,
        2,
        5,
        "1h 30m 00s",
        "2h 00m 00s",
        "1h 02m 05s",
    )
    assert bob[1] is None
    assert cy[5:8] == ("0s", "0s", "0s")
    late = shown.header.index(LATE)
    assert [r[late] for r in shown.rows] == [2, 0, 0]
    assert all(len(r) == len(shown.header) for r in shown.rows)
    assert [r[0].href for r in shown.rows] == [stems[n] + ".html" for n in ("ann", "bob", "cy")]


def test_the_markdown_index_links_to_the_markdown_reports():
    doc, _ = document(suffix=".md")
    assert [r[0].href for r in the_table(doc).rows] == [
        f"report-{n}.md" for n in ("ann", "bob", "cy")
    ]


def test_every_flag_is_listed_with_what_else_could_explain_it():
    doc, _ = document()
    section = doc.sections[1]
    assert section.id == "flags"
    listed = [flag_sub.title for group in section.blocks[1:] for flag_sub in group.blocks[1:]]
    assert sorted(listed) == sorted(flag.id for flag in FLAGS)
    flat = markdown_page(doc)
    for flag in FLAGS:
        assert flag.description in flat
        assert f"Innocent explanations: {flag.caveat}" in flat


def test_the_flags_are_in_two_groups_by_role_each_flag_in_the_order_of_the_registry():
    section = document()[0].sections[1]
    groups = section.blocks[1:]
    assert [g.title for g in groups] == [title for _, title, _ in GROUPS]
    for (role, _, what), group in zip(GROUPS, groups, strict=True):
        assert group.blocks[0].runs == (what,)
        assert [sub.title for sub in group.blocks[1:]] == [f.id for f in FLAGS if f.role == role]


def test_each_flag_says_the_unit_it_counts_in():
    flat = markdown_page(document()[0])
    for flag in FLAGS:
        assert f"Counted in {flag.unit}s." in flat


# The escaping and the no-network tests of the report's page (T071), on the index.


def hostile_table():
    rows = [row(name, name, 1, 1, 1, (1.0, 1.0, 1.0)) for name in HOSTILE]
    return made(rows)


def page_of(table, suffix=".html"):
    doc, _ = document(table, suffix)
    return html_page(doc)


def test_the_page_runs_nothing_and_fetches_nothing():
    for text in (page_of(made()), page_of(hostile_table())):
        root = parse(text)
        assert not {n.tag for n in root.walk()} & FORBIDDEN_TAGS
        for node in root.walk():
            for name, value in node.attrs.items():
                assert not name.startswith("on"), (node.tag, name)
                assert name not in FORBIDDEN_ATTRS, (node.tag, name)
                assert "http" not in (value or ""), (name, value)
                assert "//" not in (value or ""), (name, value)
                assert name != "href" or value.startswith("#") or SAFE_LINK.fullmatch(value), value
        style = root.find("style")[0].text()
        for outside in ("url(", "@import", "http"):
            assert outside not in style


def test_a_policy_in_the_page_forbids_everything_but_its_own_style():
    metas = [n for n in parse(page_of(made())).find("meta") if n.attrs.get("http-equiv")]
    assert [(m.attrs["http-equiv"], m.attrs["content"]) for m in metas] == [
        ("Content-Security-Policy", POLICY)
    ]


def test_names_that_would_break_a_page_stay_text_and_still_link_to_a_safe_file():
    text = page_of(hostile_table())
    root = parse(text)
    flat = root.text()
    for name in HOSTILE[:5]:
        assert name in flat, name
    assert "<script" not in text
    links = [n.attrs["href"] for n in root.find("a") if not n.attrs["href"].startswith("#")]
    assert len(links) == len(HOSTILE)
    assert all(SAFE_LINK.fullmatch(link) for link in links), links
    assert len(set(links)) == len(HOSTILE)


def attributes(root):
    return {(n.tag, name) for n in root.walk() for name in n.attrs}


@given(name=NAMES)
@examples(100, deadline=None)
def test_whatever_the_names_are_the_page_has_the_tags_and_attributes_of_its_template(name):
    base = parse(page_of(made([row("ann", "x", 1, 1, 1, (1.0, 1.0, 1.0))])))
    root = parse(page_of(made([row(name, name, 1, 1, 1, (1.0, 1.0, 1.0))])))
    assert [n.tag for n in root.walk()] == [n.tag for n in base.walk()]
    assert attributes(root) == attributes(base)


def test_the_outline_is_one_h1_then_the_h2_of_each_section():
    root = parse(page_of(made()))
    headings = [(n.tag, n.text()) for n in root.walk() if n.tag in {"h1", "h2", "h3", "h4"}]
    assert headings == [("h1", "Reports for 3 subjects"), ("h2", "Subjects"), ("h2", "Flags")]


def test_the_table_has_a_caption_and_every_column_is_headed():
    root = parse(page_of(made()))
    (table,) = root.find("table")
    assert table.find("caption")[0].text() == "Subjects, with the flags that found evidence in each"
    assert {th.attrs["scope"] for th in table.find("th")} == {"col"}
    assert len(table.find("th")) == 8 + len(FLAGS)


def test_a_name_in_markdown_is_escaped_and_its_link_is_a_file_name():
    text = markdown_page(document(hostile_table(), ".md")[0])
    assert "[a\\|b](report-a-b" in text
    assert "<script>" not in text
    assert "[\\<script\\>alert(1)\\</script\\>](report-script-alert-1-script.md)" in text


def test_the_notices_are_in_front_and_the_generated_data_notice_when_it_is_given():
    doc, _ = document(banners=(RAW, SYNTHETIC))
    flat = html_page(doc)
    assert flat.index("Raw report.") < flat.index("Generated data.") < flat.index('id="summary"')


# The index and the reports agree.


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    return import_synthetic(tmp_path_factory.mktemp("index") / "three.duckdb")


def test_the_index_and_each_report_give_the_same_numbers(database):
    params = EngineParams()
    with connect(database, read_only=True) as con:
        table = build_cohort_table(con, params, [])
        reports = {name: build_report(con, name, params) for name in SUBJECTS}
    doc, _ = document(table)
    shown = the_table(doc)
    assert [r[0].text for r in shown.rows] == list(SUBJECTS)
    for cells in shown.rows:
        report = reports[cells[0].text]
        engines = {e.engine: e.total for e in report.hours.engines}
        assert cells[2] == report.hours.engines[0].total.heartbeats
        assert cells[4] == report.sessions.count
        assert list(cells[5:8]) == [duration(engines[e].credited_s) for e in engines]
        for flag in report.flags.flags:
            shown_sessions = cells[shown.header.index(flag.id)]
            assert (shown_sessions > 0) == (flag.evidence_count > 0), flag.id
