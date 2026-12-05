"""A name that carries control characters is shown as escapes, never sent to the terminal.

heartline reads other people's hours, and a project called `\\x1b[2J` or a file path with
`\\x1b[5A` in it would clear the screen of whoever reads the table, or move the cursor up and write
over the rows above it. Every name from the data is shown with such a character as its escape
(`\\x1b`, and `\\t` for a tab); a line break stays. `--json` has always escaped them (JSON does).
"""

import json
import re

import pytest
from typer.testing import CliRunner

from heartline.cli import app

runner = CliRunner(env={"COLUMNS": "120"})
NINE = 1_699_952_400
HOSTILE = "\x1b[2J\x1b[31m"
SHOWN = "\\x1b[2J\\x1b[31m"
RAW = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f]")  # any control character but the line break


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    """Sixty heartbeats a second apart in one file, with a hostile project, entity and language,
    so that the session flag `single_entity_loop` has evidence naming the file."""
    folder = tmp_path_factory.mktemp("control")
    rows = [
        {
            "time": NINE + n,
            "entity": f"/src/{HOSTILE}/f.py",
            "type": "file",
            "category": "coding",
            "project": f"p{HOSTILE}",
            "language": f"L{HOSTILE}",
        }
        for n in range(60)
    ]
    source = folder / "heartbeats.json"
    source.write_text(json.dumps(rows), encoding="utf-8")
    path = folder / "control.duckdb"
    result = runner.invoke(app, ["import", str(source), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


COMMANDS = [
    ["breakdown", "--by", "project"],
    ["breakdown", "--by", "language"],
    ["sessions"],
    ["gaps"],
    ["inspect", "head"],
    ["flags", "--flag", "single_entity_loop", "--limit", "3"],
    ["flags", "--flag", "single_entity_loop", "--markdown"],
]


@pytest.mark.parametrize("command", COMMANDS, ids=lambda command: " ".join(command[:3]))
def test_no_control_character_of_a_name_reaches_the_terminal(db, command):
    result = runner.invoke(app, [*command, "--db", str(db)])
    assert result.exit_code == 0, result.output
    assert not RAW.search(result.output), repr(RAW.search(result.output).group())


def test_the_escape_is_what_is_shown_in_its_place(db):
    result = runner.invoke(app, ["breakdown", "--by", "project", "--db", str(db)])
    assert f"p{SHOWN}" in result.output


@pytest.mark.parametrize("kind", ["md", "html"])
def test_the_report_files_hold_the_escape_and_not_the_character(db, tmp_path, kind):
    out = tmp_path / f"report.{kind}"
    done = runner.invoke(app, ["report", "--db", str(db), "--out", str(out), "--format", kind])
    assert done.exit_code == 0, done.output
    written = out.read_text(encoding="utf-8")
    assert not RAW.search(written), repr(RAW.search(written).group())
    assert "x1b" in written


def test_a_tab_is_shown_as_an_escape_and_does_not_hide_what_follows_it(tmp_path):
    """Rich draws a tab as the next tab stop and a table cell showed `one` for `one<tab>two`."""
    rows = [
        {"time": NINE + n, "entity": "/a.py", "type": "file", "project": "one\ttwo"}
        for n in range(3)
    ]
    source = tmp_path / "tab.json"
    source.write_text(json.dumps(rows), encoding="utf-8")
    path = tmp_path / "tab.duckdb"
    assert runner.invoke(app, ["import", str(source), "--db", str(path)]).exit_code == 0
    result = runner.invoke(app, ["breakdown", "--by", "project", "--db", str(path)])
    assert "one\\ttwo" in result.output
