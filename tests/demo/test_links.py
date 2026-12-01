"""The link check of a built demo folder (heartline.demo.links), on small folders made here."""

from pathlib import Path

import pytest

from heartline.demo.links import broken_links, check_links


def folder(tmp_path: Path, pages: dict[str, str]) -> Path:
    for name, text in pages.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def test_links_that_resolve_are_not_reported(tmp_path):
    site = folder(
        tmp_path,
        {
            "index.html": '<a href="docs/index.html">docs</a> <a href="report.html#top">r</a>'
            '<script src="app.js"></script><link rel="stylesheet" href="docs/a.css">',
            "report.html": '<h1 id="top">r</h1><a href="index.html">back</a><a href="#top">up</a>',
            "docs/index.html": '<a href="../index.html">home</a><a href="sub/">sub</a>',
            "docs/sub/index.html": '<a name="old"></a><a href="../index.html#">x</a>',
            "docs/a.css": "",
            "app.js": "",
        },
    )
    assert broken_links(site) == []


def test_a_missing_file_a_missing_fragment_and_a_link_out_of_the_folder_are_reported(tmp_path):
    site = folder(
        tmp_path / "site",
        {
            "index.html": '<a href="gone.html">a</a><a href="page.html#nowhere">b</a>'
            '<a href="../outside.html">c</a><a href="page.html#here">ok</a>',
            "page.html": '<p id="here">x</p>',
        },
    )
    (tmp_path / "outside.html").write_text("x", encoding="utf-8")
    assert broken_links(site) == [
        "index.html: gone.html is not in the folder",
        "index.html: page.html#nowhere names an element the page does not have",
        "index.html: ../outside.html leaves the folder",
    ]


def test_an_absolute_path_a_file_url_and_a_fetch_from_outside_are_reported(tmp_path):
    site = folder(
        tmp_path,
        {
            "index.html": '<a href="/docs/index.html">a</a><a href="file:///c:/x.html">b</a>'
            '<script src="https://cdn.example/x.js"></script>'
            '<img src="http://example.org/x.png">'
            '<a href="https://example.org/">out</a><a href="mailto:a@b.example">m</a>'
            '<img src="data:image/png;base64,AAAA">',
        },
    )
    assert broken_links(site) == [
        "index.html: /docs/index.html is absolute",
        "index.html: file:///c:/x.html is absolute",
        "index.html: https://cdn.example/x.js is fetched from outside",
        "index.html: http://example.org/x.png is fetched from outside",
    ]


def test_a_link_with_a_query_or_an_escape_is_read_as_the_file_it_names(tmp_path):
    site = folder(
        tmp_path,
        {
            "index.html": '<a href="search.html?q=a#x">s</a><a href="my%20page.html">p</a>',
            "search.html": '<p id="x">x</p>',
            "my page.html": "",
        },
    )
    assert broken_links(site) == []


def test_a_folder_with_no_page_has_no_broken_link(tmp_path):
    assert broken_links(tmp_path) == []


def test_check_links_raises_with_the_count_and_the_first_problems(tmp_path):
    site = folder(tmp_path, {"index.html": '<a href="a.html">a</a><a href="b.html">b</a>'})
    with pytest.raises(ValueError, match=r"2 broken link\(s\)") as raised:
        check_links(site)
    assert "index.html: a.html is not in the folder" in str(raised.value)
    check_links(folder(tmp_path / "ok", {"index.html": '<a href="#">top</a>'}))
