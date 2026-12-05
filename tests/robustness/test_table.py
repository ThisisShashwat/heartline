"""docs/robustness.md is checked against the source and the tests (T074).

The table lists the entry points that read what somebody else wrote and the test that holds each.
Here: every entry point and every test it names exists, a row that says "property" has a
Hypothesis test among its tests, a row that is an example or a gap names a follow-up that is in the
backlog, every function in the source that reads a file is in a row (so a new reader without one
fails), every format the runner reads has its rows, and no property sets its own number of
examples, so the `ci` profile's 200 applies to all of them.
"""

import ast
import importlib
import re
from pathlib import Path

import pytest
from hypothesis import settings

from heartline.ingest.runner import READERS
from robustness.readers import readers

ROOT = Path(__file__).parents[2]
DOC = ROOT / "docs" / "robustness.md"
BACKLOG = ROOT / "docs" / "backlog.md"
KINDS = {"property", "exhaustive", "example", "gap"}

# Modules the finder reports that do not read what somebody else wrote, and why.
NOT_ENTRY_POINTS = {
    "heartline.store.migrate": "reads the package's own SQL migrations",
    # the demo build (T118a) runs from a checkout: it reads the repository's own pages and the
    # folder it has just written, which is what it scans, and no file that somebody else wrote
    "heartline.demo.public": "reads the repository's own documentation pages",
    "heartline.demo.markers": "reads the folder that the demo build has just written",
    "heartline.demo.links": "reads the folder that the demo build has just written",
}


def table_rows() -> list[dict[str, str]]:
    """The rows of the table that follows the sentence about kinds, by column name."""
    lines = DOC.read_text(encoding="utf-8").splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith("| Entry points"))
    header = [cell.strip() for cell in lines[start].strip("|").split(" | ")]
    rows = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append(
            dict(zip(header, [c.strip() for c in line.strip("|").split(" | ")], strict=True))
        )
    return rows


def spans(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


def entry_points() -> set[str]:
    return {name for row in table_rows() for name in spans(row["Entry points"])}


def resolve(dotted: str) -> object:
    """The object a dotted name stands for: the longest module prefix, then attributes."""
    parts = dotted.split(".")
    for cut in range(len(parts), 0, -1):
        try:
            found = importlib.import_module(".".join(parts[:cut]))
        except ModuleNotFoundError:
            continue
        for name in parts[cut:]:
            found = getattr(found, name)
        return found
    raise AssertionError(f"no module for {dotted}")


def test_the_table_has_rows():
    assert len(table_rows()) >= 15


@pytest.mark.parametrize("name", sorted(entry_points()))
def test_every_entry_point_in_the_table_exists(name):
    assert callable(resolve(name)), name


def definitions(path: Path) -> dict[str, ast.FunctionDef]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}


def uses_given(function: ast.FunctionDef) -> bool:
    names = {
        d.func.id
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Name)
        else getattr(d, "id", "")
        for d in function.decorator_list
    }
    return "given" in names


def named_tests(row: dict[str, str]) -> list[tuple[Path, str | None]]:
    """`(file, test name)` for each test a row names, the name None for a whole file."""
    named = []
    for reference in spans(row["Tests"]):
        file, _, name = reference.partition("::")
        named.append((ROOT / file, name or None))
    return named


@pytest.mark.parametrize("row", table_rows(), ids=lambda row: spans(row["Entry points"])[0])
def test_every_test_in_a_row_exists_and_the_kind_is_true(row):
    kind = row["Kind"]
    assert kind in KINDS, kind
    found = []
    for file, name in named_tests(row):
        assert file.is_file(), file
        if name is not None:
            tests = definitions(file)
            assert name in tests, f"{file.name} has no {name}"
            found.append(tests[name])
    if kind == "property":
        assert any(uses_given(function) for function in found), "no Hypothesis test in the row"
    if kind in {"exhaustive", "property"}:
        assert found
    if kind in {"example", "gap"}:
        assert row["Follow-up"] != "-"
        # The backlog is a working note of the repository's own history, not in a public copy.
        if BACKLOG.is_file():
            assert row["Follow-up"] in BACKLOG.read_text(encoding="utf-8")


def test_every_function_of_the_source_that_reads_a_file_is_in_a_row():
    covered = entry_points()
    covered_modules = {name.rsplit(".", 1)[0] for name in covered}
    missing = []
    for module, names in readers().items():
        if module in NOT_ENTRY_POINTS:
            assert NOT_ENTRY_POINTS[module]
            continue
        if module not in covered_modules:
            missing.append(f"{module}: no row names any function of it")
        missing += [
            f"{module}.{name}"
            for name in names
            if not name.startswith("_") and f"{module}.{name}" not in covered
        ]
    assert not missing, f"add a row to docs/robustness.md for: {missing}"


def test_every_format_the_runner_reads_has_its_row_and_its_parse_row():
    covered = entry_points()
    for module in READERS.values():
        name = module.__name__
        assert f"{name}.parse_row" in covered or name.endswith("heartline_export"), name
        assert f"{name}.read" in covered, name
    assert "heartline.ingest.formats.heartline_export.parse_row" in covered
    assert "heartline.ingest.formats.heartline_export.read_parquet" in covered


def test_no_property_sets_its_own_number_of_examples():
    """`@settings(max_examples=...)` beats the profile, so the `ci` profile's 200 would not reach
    the test. The profile is what decides."""
    assert settings.get_profile("ci").max_examples == 200
    offenders = []
    for path in sorted((ROOT / "tests" / "robustness").glob("test_*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.keyword) and node.arg == "max_examples":
                offenders.append(f"{path.name}:{node.value.lineno}")
    assert not offenders, offenders
