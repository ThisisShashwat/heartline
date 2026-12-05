"""The quickstart's commands at 80 columns print every value they print in a wide window (T128).

At 80 columns, the default of macOS Terminal and most Linux terminals and what Rich uses for a
pipe, `sessions` printed `2024…` for a time, `durations compare` cut the numbers of its columns and
`gaps` and `inspect head` cut project names and paths. A wide table is the oracle: every word in it
is in the narrow output too, and no word of the narrow output ends in an ellipsis.
"""

import re

import pytest
from typer.testing import CliRunner

from heartline.cli import app

NARROW = CliRunner(env={"COLUMNS": "80"})
WIDE = CliRunner(env={"COLUMNS": "400"})
BOX = re.compile(r"[│┌┐└┘├┤┬┴┼─|+\-]{2,}|│|\|")

COMMANDS = {
    "sessions": ["sessions", "--limit", "5"],
    "compare": ["durations", "compare", "hackatime", "wakatime"],
    "gaps": ["gaps", "--top", "3"],
    "inspect head": ["inspect", "head", "--limit", "3"],
}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("narrow")
    export, path = folder / "demo.json", folder / "demo.duckdb"
    assert NARROW.invoke(app, ["synth", "--out", str(export), "--days", "14"]).exit_code == 0
    done = NARROW.invoke(app, ["import", str(export), "--subject", "demo", "--db", str(path)])
    assert done.exit_code == 0, done.output
    return path


def words(output: str) -> set[str]:
    """What an output says: its words, with the box a table is drawn in taken away."""
    return set(BOX.sub(" ", output).split())


def run(runner, db, command):
    result = runner.invoke(app, [*COMMANDS[command], "--db", str(db)])
    assert result.exit_code == 0, result.output
    return result.output


@pytest.mark.parametrize("command", COMMANDS)
def test_nothing_is_cut(db, command):
    assert "…" not in run(NARROW, db, command)


@pytest.mark.parametrize("command", COMMANDS)
def test_every_word_of_the_wide_output_is_in_the_narrow_one(db, command):
    assert words(run(WIDE, db, command)) <= words(run(NARROW, db, command))


@pytest.mark.parametrize("command", COMMANDS)
def test_a_wide_window_still_draws_the_table(db, command):
    assert "┌" in run(WIDE, db, command)
