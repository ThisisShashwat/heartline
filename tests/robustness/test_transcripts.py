"""The transcript directory walk on trees of any shape (docs/robustness.md).

The transcript reader's lines are held by `tests/transcripts/test_claude.py` (any bytes, any JSON
object, any other JSON value). The walk reads names and not bytes, and its order is held by the
examples there. What is held here is that it finds exactly the `*.jsonl` files, once each, however
deep and however named.
"""

import tempfile
from pathlib import Path

from hypothesis import assume, given
from hypothesis import strategies as st

from heartline.transcripts.claude import walk

STEMS = st.text(alphabet="abc_-0", min_size=1, max_size=3)
SUFFIXES = st.sampled_from(["", ".jsonl", ".json", ".jsonl.bak", ".JSONL"])
FILES = st.tuples(st.lists(STEMS, max_size=3).map(tuple), STEMS, SUFFIXES)


def relative(folders: tuple[str, ...], stem: str, suffix: str) -> Path:
    return Path(*folders, stem + suffix)


def same_file(item) -> str:
    """What two generated files must not share: a name, in a file system that ignores case."""
    return str(relative(*item)).lower()


@given(st.lists(FILES, max_size=8, unique_by=same_file))
def test_the_walk_finds_exactly_the_jsonl_files_once_each(tree):
    paths = [relative(*item) for item in tree]
    parents = {parent for path in paths for parent in path.parents}
    assume(not parents & set(paths))  # a name is not a file and a folder both
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path in paths:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(b"")
        found = [path.relative_to(root.resolve()) for path in walk(root)]
    assert sorted(found) == sorted(path for path in paths if path.name.endswith(".jsonl"))
