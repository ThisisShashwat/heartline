"""The documentation of the public demo (T118a): which pages, what is cut, what links where, and a
real build whose output is searched for the markers.

The pages that are left out are the ones `internal-paths.txt` lists, and the searches use the list
of `internal-markers.toml` (tests/demo/test_markers.py holds that list to its examples). A copy
without those two files has nothing to leave out and nothing to search for, and the tests that need
them skip.
"""

import re
import shutil
from pathlib import Path

import pytest

from demo.internal import internal_pages, internal_stems
from demo.user_list import BINARY
from heartline import __version__
from heartline.demo.markers import MARKERS, internal_patterns, is_internal, scan_folder
from heartline.demo.public import (
    END,
    PAGES,
    START,
    build_public_docs,
    check_markers,
    strip_internal,
    target_of,
    unlink_missing,
    write_sources,
)

DOCS = Path(__file__).parents[2] / "docs"
# Pages that are not internal but are not the guide or the reference either: the public site is only
# those two, however public the page is.
NOT_PUBLIC_SITE = ["architecture.md", "releasing.md", "README.md", "reviewing.md"]
needs_lists = pytest.mark.skipif(
    not (MARKERS and internal_patterns()), reason="a public copy has no internal-paths.txt"
)
WANTED = [
    *["guide/index", "guide/install", "guide/import", "guide/durations", "guide/sessions"],
    *["guide/flags", "guide/privacy", "guide/report", "guide/dashboard", "guide/cohort"],
    *["cli", "formats", "schemas", "model-card"],
]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """The public documentation, built once from the repository's docs."""
    out = tmp_path_factory.mktemp("public") / "docs"
    build_public_docs(DOCS, out)
    return out


def files(root: Path):
    return [p for p in sorted(root.rglob("*")) if p.is_file() and p.suffix not in BINARY]


# --- which pages ---------------------------------------------------------------------------------


def test_the_pages_are_the_guide_and_the_four_references_the_user_named():
    assert [p.removesuffix(".md") for p in PAGES] == WANTED


def test_every_page_exists_and_none_is_one_of_the_internal_ones():
    assert all((DOCS / page).is_file() for page in PAGES)
    assert not set(PAGES) & {*internal_pages(), *NOT_PUBLIC_SITE}


@needs_lists
def test_none_of_the_pages_is_one_internal_paths_lists():
    patterns = internal_patterns()
    assert [page for page in PAGES if is_internal(f"docs/{page}", patterns)] == []


# --- what is cut ---------------------------------------------------------------------------------


def test_a_fence_on_lines_of_its_own_takes_its_lines_with_it():
    text = f"before\n{START}\nsecret\nmore\n{END}\nafter\n"
    assert strip_internal(text, "p.md") == "before\nafter\n"


def test_a_fence_inside_a_line_takes_only_its_text():
    text = f"one sentence. {START} an internal one. {END}\nnext line\n"
    assert strip_internal(text, "p.md") == "one sentence.\nnext line\n"


def test_two_fences_in_a_page_are_each_cut_and_the_text_between_stays():
    text = f"a\n{START}\nx\n{END}\nb\n{START}\ny\n{END}\nc\n"
    assert strip_internal(text, "p.md") == "a\nb\nc\n"


def test_a_page_without_a_fence_is_unchanged():
    assert strip_internal("plain\n", "p.md") == "plain\n"


def test_a_fence_that_is_not_closed_or_not_opened_is_an_error_naming_the_page():
    for text in (f"{START}\nx\n", f"x\n{END}\n", f"{START}\n{START}\nx\n{END}\n"):
        with pytest.raises(ValueError, match=r"p\.md"):
            strip_internal(text, "p.md")


def test_no_page_of_the_docs_has_a_fence_that_is_not_closed():
    for path in DOCS.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        assert text.count(START) == text.count(END), path.name


def test_a_fence_is_only_in_a_page_that_the_public_site_has():
    fenced = [
        p.relative_to(DOCS).as_posix()
        for p in DOCS.rglob("*.md")
        if START in p.read_text(encoding="utf-8")
    ]
    assert set(fenced) <= set(PAGES)


# --- links ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("link", "page", "target"),
    [
        ("install.md", "guide/index.md", "guide/install.md"),
        ("../cli.md", "guide/dashboard.md", "cli.md"),
        ("../cli.md#shared", "guide/dashboard.md", "cli.md"),
        ("flags.md", "cli.md", "flags.md"),
        ("../../x.md", "guide/a.md", "x.md"),
        ("#top", "cli.md", None),
        ("https://example.org/a.md", "cli.md", None),
        ("mailto:a@b.c", "cli.md", None),
    ],
)
def test_where_a_relative_link_goes(link, page, target):
    assert target_of(link, page) == target


def test_a_link_to_a_page_that_is_there_stays():
    text = "See [install](install.md#x) and [the CLI](../cli.md)."
    assert unlink_missing(text, "guide/index.md") == text


def test_a_link_to_a_page_that_is_not_there_becomes_its_words():
    text = "See [the log](../worklog.md) and [features](features.md#a)."
    assert unlink_missing(text, "guide/index.md") == "See the log and features."


def test_an_address_an_anchor_and_a_file_that_is_not_a_page_stay():
    text = "[a](https://example.org/x.md) [b](#here) [c](../examples/day.json)"
    assert unlink_missing(text, "guide/index.md") == text


def test_a_list_entry_that_is_only_a_link_to_a_missing_page_is_dropped():
    text = "1. [Install](install.md): a.\n2. [Features](features.md): b.\n3. [Flags](flags.md): c."
    assert unlink_missing(text, "guide/index.md") == (
        "1. [Install](install.md): a.\n3. [Flags](flags.md): c."
    )


def test_written_sources_hold_the_pages_a_home_page_and_a_configuration(tmp_path):
    write_sources(DOCS, tmp_path)
    written = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert written == sorted([*PAGES, "index.md", "conf.py"])
    assert f'release = "{__version__}"' in (tmp_path / "conf.py").read_text(encoding="utf-8")


def test_the_home_page_lists_exactly_the_pages(tmp_path):
    write_sources(DOCS, tmp_path)
    index = (tmp_path / "index.md").read_text(encoding="utf-8")
    listed = re.findall(r"^[a-z][a-z/-]*$", index, re.MULTILINE)
    assert listed == WANTED


def test_every_relative_link_left_in_a_written_page_goes_to_a_written_page(tmp_path):
    write_sources(DOCS, tmp_path)
    for page in PAGES:
        text = (tmp_path / page).read_text(encoding="utf-8")
        for link in re.findall(r"\]\(([^)\s]+)\)", text):
            target = target_of(link, page)
            if target and target.endswith(".md"):
                assert target in PAGES, (page, link)


def test_no_fence_and_no_link_to_an_internal_page_is_left_in_a_written_page(tmp_path):
    write_sources(DOCS, tmp_path)
    patterns = internal_patterns()
    for page in PAGES:
        text = (tmp_path / page).read_text(encoding="utf-8")
        assert START not in text, page
        assert END not in text, page
        for link in re.findall(r"\]\(([^)\s]+)\)", text):
            target = target_of(link, page)
            assert not (target and is_internal(f"docs/{target}", patterns)), (page, link)


# --- a real build, searched ----------------------------------------------------------------------


def test_the_public_documentation_builds_with_no_warning_and_only_its_pages(site):
    built = {p.relative_to(site).as_posix() for p in site.rglob("*.html")}
    pages = {f"{name}.html" for name in WANTED}
    assert pages <= built
    assert built - pages <= {"index.html", "genindex.html", "search.html", "404.html"}


@needs_lists
def test_the_built_site_holds_no_marker(site):
    assert scan_folder(site) == []


def test_the_scan_the_build_runs_finds_nothing_in_the_built_site(site):
    check_markers(site)


def test_the_sidebar_and_the_home_page_link_only_to_pages_that_were_built(site):
    index = (site / "index.html").read_text(encoding="utf-8")
    hrefs = re.findall(r'<a class="reference internal" href="([^"#]+)', index)
    assert hrefs, "the home page links nothing"
    for page in files(site):
        if page.suffix != ".html":
            continue
        for href in re.findall(
            r'<a class="reference internal" href="([^"#]+)', page.read_text("utf-8")
        ):
            assert (page.parent / href).resolve().is_file(), (page.name, href)
    for name in internal_stems():
        assert f"{name}.html" not in index


@needs_lists
def test_a_marker_put_into_a_built_file_stops_the_check_and_names_the_file(site, tmp_path):
    copy = tmp_path / "docs"
    shutil.copytree(site, copy)
    page = copy / "guide" / "install.html"
    text = MARKERS[0].examples[0]
    page.write_text(page.read_text(encoding="utf-8") + f"<p>{text}</p>", encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape(f"guide/install.html: {MARKERS[0].name}")) as e:
        check_markers(copy)
    assert text not in str(e.value)


@pytest.mark.skipif(not MARKERS, reason="a public copy has no internal-markers.toml")
@pytest.mark.parametrize("m", MARKERS, ids=lambda m: m.name)
def test_a_page_that_holds_any_marker_fails_the_check(m, tmp_path):
    for n, example in enumerate(m.examples):
        (tmp_path / f"p{n}.html").write_text(f"<p>{example}</p>", encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape(m.name)):
        check_markers(tmp_path)
