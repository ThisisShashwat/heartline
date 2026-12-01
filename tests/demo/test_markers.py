"""The scans for text a public copy must not hold (T118a, T125): what they find, what they leave out
and how they report it.

The markers themselves are in `internal-markers.toml`, which is not part of a public copy, so these
tests use a list of their own for the machinery. The tests of the real list (each marker finds its
examples, a figure is not found inside a longer number) skip where the file is not there.
"""

import subprocess
import zlib
from pathlib import Path

import pytest

from heartline.demo.markers import (
    BINARY,
    MARKERS,
    Hit,
    explain,
    find,
    internal_patterns,
    is_internal,
    load_markers,
    marker,
    scan_files,
    scan_folder,
    scan_tree,
    text_of,
    tree_files,
    unmatched,
)

SECRET = marker("a secret word", "words", r"xyzzy", ["xyzzy", "the XYZZY room"])
FIGURE = marker("a figure", "personal", r"(?<![\d,.])1,234(?!\d|,\d)", ["1,234 rows"], True)
LIST = [SECRET, FIGURE]

real = pytest.mark.skipif(not MARKERS, reason="a public copy has no internal-markers.toml")


def test_the_list_is_read_from_the_toml_file_and_a_copy_without_it_has_none(tmp_path):
    (tmp_path / "internal-markers.toml").write_text(
        '[[marker]]\nname = "n"\nclass = "words"\npattern = "xyzzy"\nexamples = ["xyzzy"]\n'
        "prose_only = true\n",
        encoding="utf-8",
    )
    (loaded,) = load_markers(tmp_path)
    assert (loaded.name, loaded.kind, loaded.examples, loaded.prose_only) == (
        "n",
        "words",
        ("xyzzy",),
        True,
    )
    assert loaded.pattern.search("XYZZY")
    assert load_markers(tmp_path / "nowhere") == ()


def test_find_names_each_marker_whatever_the_case_and_nothing_for_ordinary_text():
    assert find("a XyZzY here", markers=LIST) == ["a secret word"]
    assert find("a heartbeat every 120 seconds", markers=LIST) == []


def test_a_figure_is_looked_for_in_prose_and_not_in_a_script_of_numbers():
    assert find("1,234 rows", markers=LIST) == ["a figure"]
    assert find("[1,2,1,234,9]", prose=False, markers=LIST) == []


def test_a_figure_is_not_found_inside_a_longer_number():
    assert FIGURE.pattern.search("rows: 1,234.")
    for longer in ("11,234", "1,2341", "1,234,567", "1.1,234", "x,1,234"):
        assert not FIGURE.pattern.search(longer), longer


def test_a_scan_reports_the_file_and_the_kind_of_marker_in_path_order(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "b.html").write_text("<p>1,234 xyzzy</p>", encoding="utf-8")
    (tmp_path / "a.js").write_text("var x = 'xyzzy';", encoding="utf-8")
    (tmp_path / "clean.html").write_text("<p>Nothing here.</p>", encoding="utf-8")
    hits = scan_folder(tmp_path, LIST)
    assert [(h.path, h.marker) for h in hits] == [
        ("a.js", "a secret word"),
        ("docs/b.html", "a secret word"),
        ("docs/b.html", "a figure"),
    ]


def test_a_marker_in_the_name_of_a_file_is_found_too(tmp_path):
    (tmp_path / "xyzzy.txt").write_text("nothing", encoding="utf-8")
    assert scan_folder(tmp_path, LIST) == [Hit("xyzzy.txt", "a secret word")]


def test_a_binary_file_is_left_out(tmp_path):
    for suffix in sorted(BINARY):
        (tmp_path / f"x{suffix}").write_bytes(b"xyzzy")
    assert scan_folder(tmp_path, LIST) == []


def test_a_sphinx_inventory_is_read_after_its_header(tmp_path):
    header = b"# Sphinx inventory version 2\n# Project: p\n# Version: 1\n# zlib\n"
    (tmp_path / "objects.inv").write_bytes(header + zlib.compress(b"xyzzy py:module 1 x -\n"))
    assert text_of(tmp_path / "objects.inv").endswith("xyzzy py:module 1 x -\n")
    assert [h.marker for h in scan_folder(tmp_path, LIST)] == ["a secret word"]


def test_scan_files_looks_at_the_files_it_is_given_and_skips_one_that_is_not_there(tmp_path):
    (tmp_path / "a.txt").write_text("xyzzy", encoding="utf-8")
    (tmp_path / "b.txt").write_text("xyzzy", encoding="utf-8")
    assert scan_files(tmp_path, ["a.txt", "gone.txt"], LIST) == [Hit("a.txt", "a secret word")]


def test_the_error_names_where_and_which_and_never_the_text(tmp_path):
    (tmp_path / "page.html").write_text("xyzzy is here", encoding="utf-8")
    message = explain(scan_folder(tmp_path, LIST))
    assert "page.html: a secret word" in message
    assert "xyzzy" not in message
    assert "do not publish" in message


def test_the_error_says_what_was_scanned_and_shows_the_first_twenty(tmp_path):
    for n in range(23):
        (tmp_path / f"p{n:02d}.html").write_text("xyzzy", encoding="utf-8")
    message = explain(scan_folder(tmp_path, LIST), where="the tree")
    assert message.startswith("the tree holds 23 personal")
    assert "p19.html" in message
    assert "p20.html" not in message
    assert "and 3 more" in message


def test_internal_paths_are_one_path_one_folder_or_one_glob_a_line(tmp_path):
    (tmp_path / "internal-paths.txt").write_text(
        "# a comment\n\nCLAUDE.md\n  tasks/  \nscripts/real_*.py\n", encoding="utf-8"
    )
    assert internal_patterns(tmp_path) == ["CLAUDE.md", "tasks/", "scripts/real_*.py"]
    assert internal_patterns(tmp_path / "nowhere") == []


@pytest.mark.parametrize(
    ("path", "listed"),
    [
        ("CLAUDE.md", True),
        ("docs/CLAUDE.md", False),
        ("tasks/001-a.md", True),
        ("tasks.md", False),
        ("mytasks/x", False),
        ("scripts/real_rates.py", True),
        ("scripts/real_rates.pyc", False),
        ("scripts/clock_probe.py", False),
        ("logs/a/b.json", True),
    ],
)
def test_a_path_is_listed_by_its_name_its_folder_or_its_glob(path, listed):
    patterns = ["CLAUDE.md", "tasks/", "scripts/real_*.py", "logs/"]
    assert is_internal(path, patterns) is listed


def test_a_pattern_that_matches_no_file_is_reported():
    files = ["CLAUDE.md", "tasks/a.md", "scripts/real_x.py"]
    patterns = ["CLAUDE.md", "tasks/", "scripts/real_*.py", "gone.md", "docs/", "scripts/none_*.py"]
    assert unmatched(patterns, files) == ["gone.md", "docs/", "scripts/none_*.py"]


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "internal-paths.txt").write_text("notes/\nsecret-*.md\n", encoding="utf-8")
    for name, text in {
        "a.md": "xyzzy",
        "notes/b.md": "xyzzy",
        "secret-c.md": "xyzzy",
        "clean.md": "nothing",
        "ignored.md": "xyzzy",
    }.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    (tmp_path / ".gitignore").write_text("ignored.md\n", encoding="utf-8")
    git(tmp_path, "add", "a.md", "clean.md", "notes/b.md")
    (tmp_path / "new.md").write_text("xyzzy", encoding="utf-8")  # not added: still scanned
    return tmp_path


def test_the_files_of_a_repository_are_the_tracked_and_the_not_ignored(repo):
    assert tree_files(repo) == [
        ".gitignore",
        "a.md",
        "clean.md",
        "internal-paths.txt",
        "new.md",
        "notes/b.md",
        "secret-c.md",
    ]


def test_the_scan_of_a_tree_leaves_out_the_listed_paths_and_the_ignored_files(repo):
    assert scan_tree(repo, LIST) == [
        Hit("a.md", "a secret word"),
        Hit("new.md", "a secret word"),
    ]


def test_a_tracked_file_that_is_gone_from_the_disk_is_not_scanned(repo):
    git(repo, "add", "clean.md")
    (repo / "clean.md").unlink()
    assert "clean.md" not in tree_files(repo)


@real
@pytest.mark.parametrize("m", MARKERS, ids=lambda m: m.name)
def test_every_marker_finds_each_of_its_examples_whatever_the_case(m):
    assert m.examples
    for example in m.examples:
        for text in (example, example.upper(), example.lower()):
            assert m.name in find(text), text


@real
def test_every_marker_has_its_own_name_and_a_known_class():
    names = [m.name for m in MARKERS]
    assert len(set(names)) == len(names)
    assert {m.kind for m in MARKERS} == {"motive", "built", "personal", "words"}


@real
@pytest.mark.parametrize(
    "text",
    [
        "heartline reads a Hackatime export and rebuilds its sessions.",
        "Hack Club runs Hackatime.",
        "A real export is one you hold.",
        "heartline subjects copy --db real.duckdb",
        "31 sessions, 109 heartbeats and 790 gaps",
        "the users table and a Users folder",
        r"C:\Users\alice\project and c:/users/Bob/x",
        "the website at https://thisisshashwat.github.io/heartline/",
        "a pool of 4 workers and a task queue",
    ],
)
def test_ordinary_documentation_holds_no_marker(text):
    assert find(text) == []


@real
def test_a_figure_of_the_real_account_is_not_found_inside_a_longer_number():
    (figure,) = [m for m in MARKERS if m.prose_only]
    token = figure.examples[0].split()[0]
    assert figure.pattern.search(f"{token} rows")
    assert figure.pattern.search(f"rows: {token}.")
    for longer in (f"1{token}", f"{token}1", f"{token},123", f"1.{token}", f"x,{token}"):
        assert not figure.pattern.search(longer), longer
