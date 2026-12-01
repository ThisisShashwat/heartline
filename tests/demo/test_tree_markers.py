"""The whole repository against the markers (T125): no file outside `internal-paths.txt` holds one,
every path that file lists is there, and no public page links to a listed one.

This is the check CI runs on its own (the lint job). The list of markers is `internal-markers.toml`
and the list of paths `internal-paths.txt`; a copy without them has nothing to look for and these
tests skip.
"""

import re
import subprocess
from pathlib import Path, PurePosixPath

import pytest

from heartline.demo.markers import (
    MARKERS,
    explain,
    internal_patterns,
    is_internal,
    scan_tree,
    tree_files,
    unmatched,
)

ROOT = Path(__file__).parents[2]
LINK = re.compile(r"\]\(([^)\s]+)\)")
TOCTREE = re.compile(r"```\{toctree\}\n(.*?)\n```", re.DOTALL)

needs_lists = pytest.mark.skipif(
    not (MARKERS and internal_patterns(ROOT)), reason="a public copy has no internal-paths.txt"
)


def resolve(target: str, page: str) -> str | None:
    """The file that a relative link goes to, or None for an address or an anchor."""
    path = target.split("#")[0].split("?")[0]
    if not path or re.match(r"[a-z][a-z0-9+.-]*:", path, re.IGNORECASE):
        return None
    parts: list[str] = []
    for part in (PurePosixPath(page).parent / path).parts:
        if part == "..":
            parts and parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def toctree_targets(text: str, page: str) -> list[str]:
    """The pages a table of contents names (a name without its suffix is a Markdown page)."""
    names = [
        line.strip()
        for block in TOCTREE.findall(text)
        for line in block.splitlines()
        if line.strip() and not line.startswith(":")
    ]
    return [resolve(f"{name}.md" if "." not in name else name, page) or name for name in names]


def links_of(page: str) -> list[str]:
    text = (ROOT / page).read_text(encoding="utf-8")
    found = [resolve(link, page) for link in LINK.findall(text)]
    return [f for f in [*found, *toctree_targets(text, page)] if f]


@needs_lists
def test_no_file_outside_the_internal_paths_holds_a_marker():
    hits = scan_tree(ROOT)
    assert hits == [], explain(hits, where="the tree")


@needs_lists
def test_every_path_in_the_list_matches_a_file():
    assert unmatched(internal_patterns(ROOT), tree_files(ROOT)) == []


@needs_lists
def test_a_public_page_links_to_no_internal_path():
    patterns = internal_patterns(ROOT)
    pages = [
        name
        for name in tree_files(ROOT)
        if name.endswith(".md") and not is_internal(name, patterns)
    ]
    assert len(pages) > 30
    broken = [
        f"{page} -> {target}"
        for page in pages
        for target in links_of(page)
        if is_internal(target, patterns)
    ]
    assert broken == []


def test_a_link_is_read_relative_to_its_page_and_an_address_or_an_anchor_goes_nowhere():
    assert resolve("../src/a.py#x", "docs/guide/index.md") == "docs/src/a.py"
    assert resolve("cli.md", "docs/index.md") == "docs/cli.md"
    assert resolve("https://example.org/a.md", "docs/index.md") is None
    assert resolve("#top", "docs/index.md") is None
    assert resolve("mailto:a@b.c", "docs/index.md") is None


def test_a_table_of_contents_names_pages_by_their_stem():
    text = "```{toctree}\n:caption: x\n:maxdepth: 1\n\nguide/index\nREADME\nfile.txt\n```\n"
    assert toctree_targets(text, "docs/index.md") == [
        "docs/guide/index.md",
        "docs/README.md",
        "docs/file.txt",
    ]


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.mark.skipif(not MARKERS, reason="a public copy has no internal-markers.toml")
@pytest.mark.parametrize("kind", ["motive", "built", "personal", "words"])
def test_the_scan_of_a_tree_catches_every_marker_of_each_class(kind, tmp_path):
    """Each example of each marker of the class, in a file of its own: the scan names that marker
    for that file, and says nothing of the same text under a listed path."""
    git(tmp_path, "init", "-q")
    (tmp_path / "internal-paths.txt").write_text("listed/\n", encoding="utf-8")
    (tmp_path / "listed").mkdir()
    wanted = {}
    for number, m in enumerate(m for m in MARKERS if m.kind == kind):
        for n, example in enumerate(m.examples):
            name = f"page-{number}-{n}.md"
            (tmp_path / name).write_text(f"A sentence with {example} in it.\n", encoding="utf-8")
            (tmp_path / "listed" / name).write_text(example, encoding="utf-8")
            wanted[name] = m.name
    assert wanted, f"no marker of the class {kind}"
    found = {}
    for hit in scan_tree(tmp_path):
        found.setdefault(hit.path, set()).add(hit.marker)
    assert {path: wanted[path] in names for path, names in found.items()} == dict.fromkeys(
        wanted, True
    )
    assert not [path for path in found if path.startswith("listed/")]
