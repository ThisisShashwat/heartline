"""The "understand it in two minutes" proxies of the reviewer's report (T073).

Whether a reviewer understands the report in two minutes is a design target and not something this
repository can measure: no reviewer has read one. What a test can hold is what the target rests on,
and these are the proxies:

- the summary is at most 120 words and is the paragraph in front of the first section;
- the headline (the notices, the summary and the sentence that opens each section, which is all a
  reader needs to stop after) is at most `TWO_MINUTES` words, two minutes at 200 words a minute, and
  does not grow with the amount of data;
- the headline numbers are in the summary, and so before the first heading of detail, in the
  Markdown and in the page: how many heartbeats, over which days, what each engine credits, how many
  days reached 15 minutes and the streak, how many sessions and how many flags have evidence.

They are held for the synthetic day, a subject of one heartbeat, hostile names and a synthetic
history of 30 days, in both renderings.
"""

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.report.format import count, duration
from heartline.report.html import render_html
from heartline.report.markdown import SUMMARY_WORDS, render_markdown
from report.building import beat, imported, report_of
from report.htmltree import parse

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
WORDS_PER_MINUTE = 200
TWO_MINUTES = 2 * WORDS_PER_MINUTE
runner = CliRunner(env={"COLUMNS": "200"})


@pytest.fixture(scope="module", params=["day", "single", "hostile", "history"])
def report(request, tmp_path_factory):
    folder = tmp_path_factory.mktemp(request.param)
    if request.param == "day":
        db = imported(folder, "day", json.loads(DAY.read_text(encoding="utf-8")))
    elif request.param == "single":
        db = imported(folder, "single", [beat(1_700_000_000.0)])
    elif request.param == "hostile":
        names = ["<script>alert(1)</script>", "a|b", "`code` *bold*", "line\nbreak"]
        rows = [beat(1_700_000_000.0 + 30 * n, p, f"/{p}/f.py") for n, p in enumerate(names)]
        db = imported(folder, "hostile", rows)
    else:
        db = folder / "history.duckdb"
        made = folder / "history.json"
        assert runner.invoke(app, ["synth", "--out", str(made), "--days", "30"]).exit_code == 0
        done = runner.invoke(app, ["import", str(made), "--subject", "me", "--db", str(db)])
        assert done.exit_code == 0, done.output
    return report_of(db)


def words(text: str) -> int:
    return len(text.split())


def parts(markdown: str):
    """The notices, the summary and the first paragraph of each section, from the Markdown."""
    head, *sections = re.split(r"^## .+\n\n", markdown, flags=re.MULTILINE)
    paragraphs = [p for p in head.split("\n\n")[1:] if p]
    notices = [p for p in paragraphs if p.startswith("> ")]
    summary = [p for p in paragraphs if not p.startswith("> ")]
    return notices, summary, [section.split("\n\n", 1)[0] for section in sections]


def test_the_summary_is_one_paragraph_of_at_most_120_words_in_front_of_the_first_section(report):
    _, summary, openers = parts(render_markdown(report))
    assert len(summary) == 1
    assert words(summary[0]) <= SUMMARY_WORDS
    assert len(openers) == 10


def test_the_headline_can_be_read_in_two_minutes(report):
    notices, summary, openers = parts(render_markdown(report))
    headline = [*notices, *summary, *openers]
    assert sum(map(words, headline)) <= TWO_MINUTES


def test_the_headline_does_not_grow_with_the_data(report):
    """Every section opens with a sentence of its own that is no longer than 50 words, whatever the
    data holds, so a long history costs a reader no more than a short one."""
    _, _, openers = parts(render_markdown(report))
    assert max(map(words, openers)) <= 50


def flag_claim(report):
    """The part of the flags' sentence that gives the count, worked out here from the flags."""
    flags = report.flags.flags
    signs = [f for f in flags if f.role == "evidence"]
    with_evidence = [f for f in flags if f.evidence_count]
    if not with_evidence:
        return "No flag has evidence"
    if not any(f.role == "evidence" for f in with_evidence):
        return "No flag for signs that nobody was attending has evidence"
    found = sum(1 for f in signs if f.evidence_count)
    return f"{found} of {len(signs)} flags for signs that nobody was attending have evidence"


def test_the_headline_numbers_are_in_the_summary(report):
    _, (summary,), _ = parts(render_markdown(report))
    credits = [f"{e.engine} {duration(e.total.credited_s)}" for e in report.hours.engines]
    expected = [
        f"{report.source.rows:,} heartbeats",
        *credits,
        f"Days of 15 minutes or more: {report.days.active_days} of {len(report.days.days)}",
        f"streak {report.days.streak}",
        count(report.sessions.count, "session"),
        flag_claim(report),
    ]
    assert [piece for piece in expected if piece not in summary] == []


def test_the_page_says_the_same_before_its_first_heading_of_detail(report):
    root = parse(render_html(report))
    before = []
    for node in root.walk():
        if node.tag == "h2":
            break
        before.append(node.text() if node.tag == "p" else "")
    _, (summary,), _ = parts(render_markdown(report))
    plain = re.sub(r"\\(.)", r"\1", summary)
    assert any(plain == text for text in before)
