"""The document the two renderings share (T071): its shape, and the Markdown code span."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.document import Bullets, Link, Paragraph, Sub, Table
from heartline.report.markdown import _code
from heartline.report.prose import build_document
from heartline.store.connect import connect

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
SECTIONS = [
    *["source", "window", "hours", "days", "projects", "sessions", "gaps", "flags", "rhythm"],
    "limits",
]
runner = CliRunner(env={"COLUMNS": "200"})


@pytest.fixture(scope="module")
def document(tmp_path_factory):
    path = tmp_path_factory.mktemp("document") / "day.duckdb"
    args = ["import", str(DAY), "--subject", "me", "--db", str(path)]
    assert runner.invoke(app, args).exit_code == 0
    with connect(path, read_only=True) as con:
        return build_document(build_report(con, None, EngineParams()))


def tables(blocks):
    for block in blocks:
        if isinstance(block, Table):
            yield block
        elif isinstance(block, Sub):
            yield from tables(block.blocks)


def test_the_sections_come_in_a_fixed_order_with_their_own_anchors(document):
    assert [s.id for s in document.sections] == SECTIONS
    assert len({s.title for s in document.sections}) == len(SECTIONS)


def test_every_section_opens_with_a_paragraph(document):
    assert all(isinstance(s.blocks[0], Paragraph) for s in document.sections)


def test_every_table_row_has_the_columns_of_its_header_and_a_caption(document):
    found = [t for s in document.sections for t in tables(s.blocks)]
    assert len(found) >= 10
    for table in found:
        assert table.caption
        assert all(len(row) == len(table.header) for row in table.rows), table.caption


def test_the_limits_are_a_list_of_the_fixed_sentences(document):
    limits = document.sections[-1].blocks[-1]
    assert isinstance(limits, Bullets)
    assert len(limits.items) >= 4


def test_the_subject_and_the_summary_are_on_the_document(document):
    assert document.title == "Report for me"
    assert document.summary[0].startswith("11 heartbeats")


@pytest.mark.parametrize("href", ["report-a.html", "a.md", "a-b.2.html", "0.md"])
def test_a_link_goes_to_a_file_name_of_the_folder(href):
    link = Link("a name", href)
    assert (link.text, link.href, str(link)) == ("a name", href, "a name")


@pytest.mark.parametrize(
    "href",
    [
        *["", "../a.html", "a/b.html", "a\\b.html", "a b", ".hidden", "-a"],
        *[
            "http://a",
            "a?b",
            "a#b",
            "A.html",
            "a_b.html",
            "javascript:alert(1)",
            "a.html\n",
            "é.md",
        ],
    ],
)
def test_anything_else_is_refused_as_a_link_target(href):
    with pytest.raises(ValueError, match="a link goes to a file name"):
        Link("x", href)


@pytest.mark.parametrize(
    ("value", "span"),
    [
        ("coding_only", "`coding_only`"),
        ("a`b", "``a`b``"),
        ("`edge`", "`` `edge` ``"),
        ("two  words\n", "`two words`"),
    ],
)
def test_a_code_span_has_a_fence_longer_than_any_backticks_inside_it(value, span):
    assert _code(value) == span
