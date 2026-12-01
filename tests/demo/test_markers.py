"""The markers a public demo must not hold (T118a): the list in one place, and what the scan does.

The list is `heartline.demo.markers.MARKERS`. Each marker has an example the pattern finds, the
figures of the real account are each found in the reports that print them (so the list cannot go
stale), and the scan reports where and which kind of marker, never the text.
"""

import zlib
from pathlib import Path

import pytest

from heartline.demo.markers import (
    BINARY,
    MARKERS,
    REAL_FIGURES,
    explain,
    figure,
    find,
    marker,
    scan_folder,
    text_of,
)

DOCS = Path(__file__).parents[2] / "docs"
USER_LIST = [
    "the author's name",
    "the author's account name",
    "a Windows home folder",
    "the organisation the work is for",
    "the log of agent runs",
    "the scheduler",
    "a figure of the real account",
]


def test_the_markers_the_user_named_are_in_the_list():
    assert set(USER_LIST) <= {m.name for m in MARKERS}


def test_every_marker_has_its_own_name():
    names = [m.name for m in MARKERS]
    assert len(set(names)) == len(names)


@pytest.mark.parametrize("m", MARKERS, ids=lambda m: m.name)
def test_every_marker_finds_its_example_whatever_the_case(m):
    assert m.name in find(m.example)
    assert m.name in find(m.example.upper())
    assert m.name in find(m.example.lower())


@pytest.mark.parametrize(
    "text",
    [
        "The author",
        "author@example.org",
        "my account is me",
        "https://github.com/ThisisShashwat/heartline",
        "C:\\Users\\someone\\AppData",
        "D:/Users/someone",
        '{"path": "C:\\\\Users\\\\x"}',
        "run by The team",
        "the team",
        "runs.jsonl",
        "the scheduler launches workers",
        "Scheduler",
    ],
)
def test_the_markers_the_user_named_each_find_a_plain_example(text):
    assert find(text)


@pytest.mark.parametrize(
    "text",
    [
        "heartline reads a Hackatime export and rebuilds its sessions.",
        "Hack Club runs Hackatime.",
        "A real export is one you hold.",
        "heartline subjects copy --db real.duckdb",
        "31 sessions, 109 heartbeats and 790 gaps",
        "the users table and a Users folder",
    ],
)
def test_ordinary_documentation_holds_no_marker(text):
    assert find(text) == []


def test_a_figure_of_the_account_is_not_found_inside_a_longer_number():
    pattern = marker("n", figure("7,464"), "7,464")
    assert pattern.pattern.search("7,464 rows")
    assert pattern.pattern.search("rows: 7,464.")
    for longer in ("17,464", "7,4641", "7,464,123", "1.7,464", "x,7,464"):
        assert not pattern.pattern.search(longer), longer


def test_a_figure_is_looked_for_in_prose_and_not_in_a_script_of_numbers():
    assert find("7,464 rows") == ["a figure of the real account"]
    assert find("[1,2,7,464,9]", prose=False) == []
    assert find("[7,464]", prose=False) == []


@pytest.mark.parametrize("number", REAL_FIGURES)
def test_each_figure_of_the_account_is_one_the_reports_of_the_real_export_print(number):
    printed = " ".join(
        (DOCS / name).read_text(encoding="utf-8")
        for name in ("export-check.md", "signals.md", "formats.md")
    )
    assert number in printed


def test_a_scan_reports_the_file_and_the_kind_of_marker_in_path_order(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "b.html").write_text("<p>The author</p>", encoding="utf-8")
    (tmp_path / "a.js").write_text("var path = 'C:\\\\Users\\\\x';", encoding="utf-8")
    (tmp_path / "clean.html").write_text("<p>Nothing here.</p>", encoding="utf-8")
    hits = scan_folder(tmp_path)
    assert [(h.path, h.marker) for h in hits] == [
        ("a.js", "a Windows home folder"),
        ("docs/b.html", "the author's name"),
    ]


def test_a_binary_file_is_left_out(tmp_path):
    for suffix in sorted(BINARY):
        (tmp_path / f"x{suffix}").write_bytes(b"The author")
    assert scan_folder(tmp_path) == []


def test_a_sphinx_inventory_is_read_after_its_header(tmp_path):
    header = b"# Sphinx inventory version 2\n# Project: p\n# Version: 1\n# zlib\n"
    (tmp_path / "objects.inv").write_bytes(
        header + zlib.compress(b"scheduler py:module 1 x -\n")
    )
    assert text_of(tmp_path / "objects.inv").endswith("scheduler py:module 1 x -\n")
    assert [h.marker for h in scan_folder(tmp_path)] == ["the scheduler"]


def test_the_error_names_where_and_which_and_never_the_text(tmp_path):
    (tmp_path / "page.html").write_text("The author is here", encoding="utf-8")
    message = explain(scan_folder(tmp_path))
    assert "page.html: the author's name" in message
    assert "The author" not in message
    assert "do not publish" in message


def test_the_error_shows_the_first_twenty_and_counts_the_rest(tmp_path):
    for n in range(23):
        (tmp_path / f"p{n:02d}.html").write_text("scheduler", encoding="utf-8")
    message = explain(scan_folder(tmp_path))
    assert "holds 23 personal" in message
    assert "p19.html" in message
    assert "p20.html" not in message
    assert "and 3 more" in message
