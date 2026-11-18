"""The examples in the docs are the real output of the commands they show."""

import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
BLOCK = re.compile(r"```text\n(\$ heartline [^\n]*)\n(.*?)```", re.DOTALL)

# The width the example output in docs/durations.md was captured at.
runner = CliRunner(env={"COLUMNS": "130"})


def examples(page: str) -> list[tuple[str, str]]:
    """The (command, output) pairs of the fenced text blocks that start with `$ heartline`."""
    return BLOCK.findall((DOCS / page).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def synthetic_day(tmp_path_factory):
    db = tmp_path_factory.mktemp("docs") / "day.duckdb"
    source = DOCS / "examples" / "synthetic-day.json"
    result = runner.invoke(app, ["import", str(source), "--subject", "demo", "--db", str(db)])
    assert result.exit_code == 0, result.output
    return db


def test_the_durations_page_has_examples():
    assert len(examples("durations.md")) == 6


def test_the_sessions_page_has_examples():
    assert len(examples("sessions.md")) == 2


@pytest.mark.parametrize(
    ("command", "shown"), [*examples("durations.md"), *examples("sessions.md")]
)
def test_examples_match_the_command(synthetic_day, command, shown):
    arguments = command.removeprefix("$ heartline ").split()
    if arguments[0] == "verify":
        # `verify` reads a file named relative to the repository and has no database. A mismatch
        # exits with status 1, which the page says.
        arguments = [str(ROOT / part) if part.startswith("docs/") else part for part in arguments]
        result = runner.invoke(app, arguments)
        assert result.exit_code in (0, 1), result.output
    else:
        result = runner.invoke(app, [*arguments, "--db", str(synthetic_day)])
        assert result.exit_code == 0, result.output
    assert result.output.rstrip() == shown.rstrip()
