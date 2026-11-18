"""The package layout in docs/architecture.md section 4 is the layout of src/heartline.

Each line of its code block names a package, then lists its modules between braces and its
sub-folders after them. A module added, renamed or removed without the page following fails this.
"""

import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
PACKAGE = ROOT / "src" / "heartline"
ARCHITECTURE = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")

LINE = re.compile(r"^ {2}([\w/]+)/\s+\{([^}]*)\}(.*)$")


def documented() -> dict[str, tuple[set[str], set[str]]]:
    """Package path to (its modules, its sub-folders), as section 4 lists them."""
    section = ARCHITECTURE.split("## 4. Package layout", 1)[1].split("**Layering.**", 1)[0]
    block = re.search(r"```\n(src/heartline/.*?)```", section, re.DOTALL)[1]
    found = {}
    for line in block.splitlines():
        if match := LINE.match(line):
            path, modules, rest = match.groups()
            found[path] = (
                {name.strip() for name in modules.split(",")},
                set(re.findall(r"(\w+)/", rest)),
            )
    return found


def on_disk(path: str) -> tuple[set[str], set[str]]:
    folder = PACKAGE / path
    modules = {p.stem for p in folder.glob("*.py") if p.stem != "__init__"}
    folders = {p.name for p in folder.iterdir() if p.is_dir() and p.name != "__pycache__"}
    return modules, folders


def test_the_block_lists_the_packages():
    assert set(documented()) >= {"commands", "durations", "ingest", "privacy", "synth", "web"}


def test_every_package_folder_is_listed():
    listed = set(documented())
    packages = {
        p.relative_to(PACKAGE).as_posix()
        for p in PACKAGE.rglob("*")
        if p.is_dir() and list(p.glob("*.py")) and "__pycache__" not in p.parts
    }
    assert sorted(packages - listed) == []


def test_every_listed_package_exists_with_the_modules_and_folders_listed():
    for path, (modules, folders) in documented().items():
        assert on_disk(path) == (modules, folders), path
