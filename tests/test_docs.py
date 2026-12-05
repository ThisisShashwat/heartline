"""The examples in the docs are the real output of the commands they show."""

import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from synthetic_cohort import import_synthetic

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
BLOCK = re.compile(r"```text\n(\$ heartline [^\n]*)\n(.*?)```", re.DOTALL)

# The width the example output in the docs was captured at: 130 columns on a legacy Windows console,
# where Rich takes one off, so 129 for the text. `plain_terminal` (conftest.py) makes every platform
# draw at the width it is given, hence 129 here.
runner = CliRunner(env={"COLUMNS": "129"})

# The cohort page's commands run against three synthetic subjects (`tests/synthetic_cohort.py`),
# the others' against one imported example file under docs/examples/.
COHORT = "three synthetic subjects"
PAGES = {
    "durations.md": "synthetic-day.json",
    "sessions.md": "synthetic-day.json",
    "breakdown.md": "synthetic-projects.json",
    "gaps.md": "synthetic-day.json",
    "flags.md": "synthetic-flags.json",
    "cli.md": "synthetic-day.json",
    "cohort.md": COHORT,
}

# An example that shows an error ends with a non-zero exit status, which the page says.
STATUS = {"$ heartline sessions --tz Nowhere/Land": 1}


def examples(page: str) -> list[tuple[str, str]]:
    """The (command, output) pairs of the fenced text blocks that start with `$ heartline`."""
    return BLOCK.findall((DOCS / page).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    """`database(name)` is a database holding the example file `name` under the subject `demo`."""
    folder = tmp_path_factory.mktemp("docs")
    made = {}

    def imported(name: str) -> Path:
        if name == COHORT and name not in made:
            made[name] = import_synthetic(folder / "cohort.duckdb")
        if name not in made:
            db = folder / f"{name}.duckdb"
            source = DOCS / "examples" / name
            args = ["import", str(source), "--subject", "demo", "--db", str(db)]
            result = runner.invoke(app, args)
            assert result.exit_code == 0, result.output
            made[name] = db
        return made[name]

    return imported


def test_the_pages_have_the_examples_they_show():
    counts = {page: len(examples(page)) for page in PAGES}
    assert counts == {
        "durations.md": 6,
        "sessions.md": 2,
        "breakdown.md": 3,
        "gaps.md": 1,
        "flags.md": 2,
        "cli.md": 3,
        "cohort.md": 3,
    }


@pytest.mark.parametrize(
    ("page", "command", "shown"),
    [(page, command, shown) for page in PAGES for command, shown in examples(page)],
)
def test_examples_match_the_command(database, page, command, shown):
    arguments = command.removeprefix("$ heartline ").split()
    if arguments[0] == "verify":
        # `verify` reads a file named relative to the repository and has no database. A mismatch
        # exits with status 1, which the page says.
        arguments = [str(ROOT / part) if part.startswith("docs/") else part for part in arguments]
        result = runner.invoke(app, arguments)
        assert result.exit_code in (0, 1), result.output
    else:
        result = runner.invoke(app, [*arguments, "--db", str(database(PAGES[page]))])
        assert result.exit_code == STATUS.get(command, 0), result.output
    assert result.output.rstrip() == shown.rstrip()
