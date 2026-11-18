"""The documentation site: it builds with one command, strictly, and has no broken internal link.

`sphinx-build -W` turns every warning into a failure, and an unknown document, a link to a heading
that is not there and a page that is in no table of contents are all warnings. The built HTML is
checked again, by reading every `href` in it, so a link the tool let through is still found.
"""

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"

# The command the README gives for building the site; the tests run it with an output folder.
COMMAND = "uv run sphinx-build -W --keep-going -b html docs site"


def build(source: Path, out: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "sphinx", "-W", "--keep-going", "-q", "-b", "html", source, out],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    result = build(DOCS, out)
    assert result.returncode == 0, result.stderr
    assert result.stderr.strip() == ""
    return out


def pages_of(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.md"))


def test_the_strict_build_passes_and_writes_a_page_for_every_document(site):
    sources = [*pages_of(DOCS), *pages_of(DOCS / "guide")]
    assert len(sources) > 30
    for source in sources:
        html = site / source.relative_to(DOCS).with_suffix(".html")
        assert html.is_file(), f"{source} has no page"


def test_the_readme_gives_the_command_the_tests_run():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert COMMAND in readme


def anchors_of(html: Path) -> set[str]:
    return set(re.findall(r'\sid="([^"]+)"', html.read_text(encoding="utf-8")))


def test_every_internal_link_in_the_built_pages_resolves(site):
    broken = []
    ids = {}
    for page in site.rglob("*.html"):
        for href in re.findall(r'<a [^>]*?href="([^"]+)"', page.read_text(encoding="utf-8")):
            parts = urlsplit(href)
            if parts.scheme or parts.netloc:
                continue
            target = (page.parent / unquote(parts.path)).resolve() if parts.path else page
            if not target.is_file():
                broken.append(f"{page.relative_to(site)} -> {href}")
            elif parts.fragment:
                ids.setdefault(target, anchors_of(target))
                if parts.fragment not in ids[target]:
                    broken.append(f"{page.relative_to(site)} -> {href}")
    assert broken == []


def linked_from(page: Path) -> set[str]:
    return set(re.findall(r"\]\(([^)#\s]+\.md)", page.read_text(encoding="utf-8")))


def test_every_page_is_in_the_index_of_the_docs_folder():
    # index.md is the site's home and changelog.md includes the root CHANGELOG.md: neither is a
    # page to read in order. The guide's pages are listed by the guide's own index.
    pages = {p.name for p in pages_of(DOCS)} - {"README.md", "index.md", "changelog.md"}
    assert sorted(pages - linked_from(DOCS / "README.md")) == []


def test_every_page_of_the_guide_is_in_the_guides_index():
    pages = {p.name for p in pages_of(DOCS / "guide")} - {"index.md"}
    assert sorted(pages - linked_from(DOCS / "guide" / "index.md")) == []


def test_a_broken_link_fails_the_build(tmp_path):
    """The same settings as the real site, on a page with a link to nothing and one to a heading
    that is not there."""
    source = tmp_path / "docs"
    source.mkdir()
    (source / "conf.py").write_text(
        (DOCS / "conf.py").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (source / "index.md").write_text(
        "# Home\n\n## Real heading\n\n[to a page](missing.md)\n\n[to a heading](index.md#nope)\n",
        encoding="utf-8",
    )
    result = build(source, tmp_path / "out")
    assert result.returncode != 0
    assert "missing" in result.stderr
    assert "nope" in result.stderr


def test_a_page_in_no_table_of_contents_fails_the_build(tmp_path):
    source = tmp_path / "docs"
    source.mkdir()
    (source / "conf.py").write_text(
        (DOCS / "conf.py").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (source / "index.md").write_text("# Home\n", encoding="utf-8")
    (source / "orphan.md").write_text("# Orphan\n", encoding="utf-8")
    result = build(source, tmp_path / "out")
    assert result.returncode != 0
    assert "orphan" in result.stderr
