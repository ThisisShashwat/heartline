"""The demo's sample report (T100): a reviewer's report of one synthetic subject that says it is
synthetic, links back to the demo's home page, and has no script and no fetch."""

import html
import re

import pytest

from heartline.demo.report import FILE, HOME, NOTICE, SUBJECT, render_sample, write_sample
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.html import render_html
from heartline.report.prose import CONTEXT_GROUP, EVIDENCE_GROUP, GROUPS
from heartline.store.connect import connect


@pytest.fixture(scope="module")
def page(database):
    return render_sample(database[0])


def test_it_is_the_report_of_the_synthetic_subject(page):
    assert f"<title>Report for {SUBJECT}</title>" in page
    assert "<h2" in page


def test_it_says_in_its_first_lines_that_it_is_synthetic(page):
    start = html.unescape(page[: page.index("</header>")])
    assert "Demo data, synthetic." in start
    assert "not a person's time" in start
    assert "Generated data." in start  # the report's own notice of a subject from `heartline synth`


def test_its_flags_are_in_the_two_groups_and_the_sparse_prompts_have_their_evidence(page):
    """T119: the sample shows what a reviewer sees of an unattended agent run."""
    for _, title, _ in GROUPS:
        assert f"<strong>{title}</strong>" in page
    assert page.index(EVIDENCE_GROUP) < page.index(CONTEXT_GROUP)
    assert "Evidence for sparse_prompts" in page
    assert "Evidence for agent_tool_only" in page


def test_it_has_no_script_and_fetches_nothing(page):
    assert "<script" not in page.lower()
    assert not re.search(r"\s(src|srcset|data|action|poster|ping)=", page)
    assert not re.search(r"https?://", page)
    assert "default-src 'none'" in page  # the page's own policy forbids a fetch as well


def test_its_only_link_out_is_the_one_back_to_the_home_page(page):
    links = re.findall(r'href="([^"]*)"', page)
    outside = [link for link in links if not link.startswith("#")]
    assert outside == [HOME]
    assert page.index(f'href="{HOME}"') < page.index('class="page"')


def test_the_report_without_the_demos_additions_has_no_link_out_at_all(database):
    with connect(database[0], read_only=True) as con:
        plain = render_html(build_report(con, SUBJECT, EngineParams()), NOTICE)
    assert [h for h in re.findall(r'href="([^"]*)"', plain) if not h.startswith("#")] == []


def test_it_is_written_to_report_html(database, tmp_path):
    target = write_sample(database[0], tmp_path)
    assert target == tmp_path / FILE
    assert target.read_text(encoding="utf-8") == render_sample(database[0])
