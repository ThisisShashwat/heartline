"""The Markdown rendering of the report (T070).

The synthetic day (docs/examples) gives a golden that was read through by hand: the numbers in it
are those worked out in `test_hours.py`, `test_gaps.py` and docs/durations.md (Hackatime 750 s,
WakaTime 1,650 s, Wakapi 450 s; ten gaps of 13,650 s). Other datasets test what the golden does not:
names that Markdown would read as markup, a window with nothing in it, a subject of one heartbeat.
"""

import json
import re
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline import __version__
from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.flags.rules import all_flags
from heartline.report.build import build_report
from heartline.report.markdown import SUMMARY_WORDS, render_markdown, summary
from heartline.report.prose import redacted_banner
from heartline.store.connect import connect
from report.building import beat, imported, report_of

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
HEADINGS = [
    *["Source", "Window", "Hours", "Days", "Projects", "Sessions", "Gaps", "Flags", "Rhythm"],
    "What this report cannot tell you",
]
runner = CliRunner(env={"COLUMNS": "200"})


@pytest.fixture(scope="module")
def day(tmp_path_factory):
    folder = tmp_path_factory.mktemp("markdown")
    rows = json.loads(DAY.read_text(encoding="utf-8"))
    return imported(folder, "day", rows)


@pytest.fixture(scope="module")
def hostile(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hostile")
    names = ["<script>alert(1)</script>", "a|b", "`code` *bold* [link](x)", "line\nbreak"]
    rows = [beat(1_700_000_000.0 + 30 * n, name, f"/{name}/f.py") for n, name in enumerate(names)]
    return imported(folder, "hostile", rows)


@pytest.fixture(scope="module")
def single(tmp_path_factory):
    return imported(tmp_path_factory.mktemp("single"), "single", [beat(1_700_000_000.0)])


def test_the_synthetic_day_as_a_reviewed_golden(day, snapshot):
    assert render_markdown(report_of(day)) == snapshot


def test_the_sections_come_in_the_order_of_the_model(day):
    text = render_markdown(report_of(day))
    assert re.findall(r"^## (.+)$", text, re.MULTILINE) == HEADINGS


def test_each_section_opens_with_a_plain_sentence_and_not_a_table(day):
    text = render_markdown(report_of(day))
    for body in re.split(r"^## .+\n\n", text, flags=re.MULTILINE)[1:]:
        first = body.split("\n\n", 1)[0]
        assert not first.startswith(("|", "#", "-")), first
        assert first.rstrip().endswith((".", ":")), first


def test_the_same_data_gives_the_same_bytes_whatever_the_clock_says(day, monkeypatch):
    first = render_markdown(report_of(day))
    monkeypatch.setattr(time, "time", lambda: 4_000_000_000.0)
    assert render_markdown(report_of(day)) == first


def test_no_version_and_no_path_are_in_the_body(day):
    text = render_markdown(report_of(day))
    assert __version__ not in text
    assert str(day.parent) not in text
    assert "duckdb" not in text.lower()


def test_a_raw_report_opens_with_the_banner_and_a_redacted_one_does_not(day):
    report = report_of(day)
    lines = render_markdown(report).split("\n\n")
    assert lines[0] == "# Report for me"
    assert lines[1].startswith("> **Raw report.**")
    assert "Do not forward" in lines[1]
    assert "Raw report" not in render_markdown(report, None)


def test_a_redacted_banner_names_the_salt_id_and_each_option_and_replaces_the_raw_one(day):
    banner = redacted_banner("0a1b2c3d", {"release", "main"}, True, True, True)
    lines = render_markdown(report_of(day), banner).split("\n\n")
    assert lines[1] == (
        "> **Redacted report.** Project, file, branch and machine names are pseudonyms made with "
        "salt `0a1b2c3d`, which is the salt's id and not the salt. Branches kept as they are: "
        "main, release. The subject is a label its author chose. Every time was moved by whole "
        "weeks: the dates are not the real ones. Every time was cut to a whole second. Hours, "
        "gaps and the rhythm of the day are as they were, and can still identify a person to "
        "someone who knows their habits."
    )
    assert "Raw report" not in "\n\n".join(lines)


def test_a_redacted_banner_says_only_what_was_done_and_never_how_much(day):
    banner = redacted_banner("0a1b2c3d", {"main"}, False, False, False)
    text = render_markdown(report_of(day), banner).split("\n\n")[1]
    assert "label" not in text
    assert "moved" not in text
    assert "whole second" not in text
    assert "weeks" not in text


def test_a_branch_the_author_kept_is_escaped_like_any_name_from_the_data(day):
    banner = redacted_banner("0a1b2c3d", {"a|b", "<script>"}, False, False, False)
    text = render_markdown(report_of(day), banner).split("\n\n")[1]
    assert "\\<script\\>, a\\|b" in text


@pytest.mark.parametrize("name", ["day", "hostile", "single"])
def test_the_summary_is_at_most_120_words_and_comes_before_the_first_section(name, request):
    report = report_of(request.getfixturevalue(name))
    text = render_markdown(report)
    assert len(summary(report).split()) <= SUMMARY_WORDS
    assert text.index(summary(report)) < text.index("## Source")


def test_the_summary_is_short_for_every_example_file_of_the_repository(tmp_path):
    """Each file in docs/examples is imported under its own name and every report is held to the
    limit, whatever the format (a listing, an export, a wakatime-cli array)."""
    path = tmp_path / "examples.duckdb"
    examples = sorted(DAY.parent.glob("synthetic-*.json"))
    assert len(examples) >= 4
    for example in examples:
        args = ["import", str(example), "--subject", example.stem, "--db", str(path)]
        result = runner.invoke(app, args)
        assert result.exit_code == 0, (example.name, result.output)
    with connect(path, read_only=True) as con:
        for example in examples:
            report = build_report(con, example.stem, EngineParams())
            assert len(summary(report).split()) <= SUMMARY_WORDS, example.name
            assert render_markdown(report).count("\n## ") == len(HEADINGS), example.name


def with_evidence(report, *ids):
    """`report` with one piece of evidence counted for each flag in `ids`."""
    flags = [
        f.model_copy(update={"evidence_count": 1}) if f.id in ids else f for f in report.flags.flags
    ]
    return report.model_copy(update={"flags": report.flags.model_copy(update={"flags": flags})})


def test_the_summary_says_what_the_engines_credit_and_that_no_flag_has_evidence(day):
    assert summary(report_of(day)) == (
        "11 heartbeats, 2023-11-14 to 2023-11-14 (UTC). "
        "The engines credit hackatime 12m 30s, wakatime 27m 30s, wakapi 7m 30s. "
        "Days of 15 minutes or more: 0 of 1, streak 0. 3 sessions. "
        "No flag has evidence, which shows nothing either way."
    )


def test_the_summary_says_when_only_the_flags_about_the_tool_have_evidence(day):
    context = [f.id for f in all_flags() if f.role == "context"]
    said = summary(with_evidence(report_of(day), context[0]))
    assert said.endswith(
        "3 sessions. No flag for signs that nobody was attending has evidence; "
        f"1 of {len(context)} flags for what produced the heartbeats do, which a person using "
        "the same tool shows too."
    )


def test_the_summary_counts_each_group_when_a_sign_has_evidence(day):
    signs = [f.id for f in all_flags() if f.role == "evidence"]
    context = [f.id for f in all_flags() if f.role == "context"]
    said = summary(with_evidence(report_of(day), signs[0], signs[1], context[0]))
    assert said.endswith(
        f"3 sessions. 2 of {len(signs)} flags for signs that nobody was attending have evidence, "
        f"which is not a verdict, and 1 of {len(context)} flags for what produced the "
        "heartbeats do."
    )


def test_a_summary_with_every_flag_firing_is_still_within_the_limit(day):
    report = report_of(day)
    everything = with_evidence(report, *(f.id for f in all_flags()))
    assert len(summary(everything).split()) <= SUMMARY_WORDS


def test_names_that_markdown_would_read_as_markup_stay_names(hostile):
    text = render_markdown(report_of(hostile))
    assert "<script>" not in text
    assert "\\<script\\>alert(1)\\</script\\>" in text
    assert "a\\|b" in text
    assert "line break" in text


def test_every_table_row_has_the_columns_of_its_header(hostile, day):
    for db in (hostile, day):
        width = None
        for line in render_markdown(report_of(db)).splitlines():
            if not line.startswith("|"):
                width = None
                continue
            pipes = len(re.findall(r"(?<!\\)\|", line))
            width = pipes if width is None else width
            assert pipes == width, line


def test_a_named_project_comes_first_and_a_missing_one_is_said_so(hostile):
    report = report_of(hostile, projects=("a|b", "nope"))
    text = render_markdown(report)
    assert "Named first: a\\|b, nope." in text
    assert "No heartbeat has: nope." in text
    assert "No heartbeat has nope." in summary(report)
    group = text.split("### Projects, group attribution")[1].split("###")[0]
    assert group.index("a\\|b") < group.index("script")


def test_a_window_with_nothing_in_it_says_so_in_each_section(day):
    window = (1_800_000_000.0, float("inf"))
    text = render_markdown(report_of(day, EngineParams(window=window)))
    for sentence in ("There are no sessions.", "There are no gaps.", "No time was credited."):
        assert sentence in text
    assert "The report covers from " in text


def test_the_days_table_shows_the_last_31_days_and_says_how_many_there_are(tmp_path):
    rows = [beat(1_700_000_000.0 + 86_400 * n) for n in range(40)]
    text = render_markdown(report_of(imported(tmp_path, "long", rows)))
    days = text.split("## Days")[1].split("## Projects")[0]
    assert "40 days with heartbeats" in days
    assert "The last 31 days:" in days
    assert len(re.findall(r"^\| 2023-", days, re.MULTILINE)) == 31
    assert "2023-11-14 " not in days  # the first day is one of the nine left out


def test_a_breakdown_shows_its_first_15_rows_and_counts_the_rest(tmp_path):
    rows = [beat(1_700_000_000.0 + 30 * n, f"project-{n:02d}") for n in range(20)]
    text = render_markdown(report_of(imported(tmp_path, "many", rows)))
    group = text.split("### Projects, group attribution")[1].split("###")[0]
    assert len(re.findall(r"^\| project-", group, re.MULTILINE)) == 15
    assert "and 5 more rows" in group


def test_a_scope_with_an_underscore_is_set_in_a_code_span_without_a_backslash(day):
    text = render_markdown(report_of(day, EngineParams(scope="coding_only")))
    assert "scope `coding_only`." in text
    assert "coding\\_only" not in text


def test_one_session_and_one_gap_are_not_plural(tmp_path):
    two = imported(tmp_path, "two", [beat(1_700_000_000.0), beat(1_700_000_030.0)])
    text = render_markdown(report_of(two))
    assert "1 session, split where heartbeats are more than 900 s apart" in text
    assert "1 gap between heartbeats, by length:" in text
    assert "1 sessions" not in text
    assert "1 gaps" not in text


def test_one_heartbeat_renders_every_section(single):
    text = render_markdown(report_of(single))
    assert re.findall(r"^## (.+)$", text, re.MULTILINE) == HEADINGS
    assert "There are no gaps." in text
