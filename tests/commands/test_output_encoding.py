"""A name that the output's encoding has no byte for is escaped, not a crash.

On Windows a command whose output goes to a pipe or a file writes in the ANSI code page (cp1252 in
the United States and western Europe), and a project called `🚀 launch` or a file in a folder named
in Japanese has characters that code page cannot hold. Python's strict default turned the first such
cell into `error: 'charmap' codec can't encode character ...` halfway through a table. A name the
encoding can hold (`café` in cp1252) is printed as it is.
"""

import json
import os
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from heartline.cli import app

CP1252 = CliRunner(env={"COLUMNS": "200"}, charset="cp1252")
NINE = 1_699_952_400
PROJECTS = ["🚀 launch"] * 5 + ["café"] * 4 + ["プロジェクト"] * 3  # the first is the commonest


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("encoding")
    rows = [
        {
            "time": NINE + 10 * n,
            "entity": f"/src/{project}/f{n}.py",
            "type": "file",
            "category": "coding",
            "project": project,
        }
        for n, project in enumerate(PROJECTS)
    ]
    source = folder / "heartbeats.json"
    source.write_text(json.dumps(rows), encoding="utf-8")
    path = folder / "encoding.duckdb"
    result = CliRunner().invoke(app, ["import", str(source), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


COMMANDS = [
    ["breakdown", "--by", "project"],
    ["sessions"],
    ["gaps"],
    ["inspect", "head"],
]


@pytest.mark.parametrize("command", COMMANDS, ids=lambda command: command[0])
def test_a_name_the_encoding_cannot_hold_is_escaped(db, command):
    result = CP1252.invoke(app, [*command, "--db", str(db)])
    assert result.exception is None or isinstance(result.exception, SystemExit), result.exception
    assert result.exit_code == 0, result.output
    assert "\\U0001f680" in result.output


def test_only_what_the_encoding_cannot_hold_is_escaped(db):
    result = CP1252.invoke(app, ["breakdown", "--by", "project", "--db", str(db)])
    assert "café" in result.output
    assert "\\u30d7\\u30ed\\u30b8\\u30a7\\u30af\\u30c8" in result.output


def test_a_table_with_an_escaped_name_is_laid_out_at_the_width_of_the_escape(db):
    """The escape is longer than the character, so a table that escaped after the layout ran past
    its box on those rows."""
    output = CP1252.invoke(app, ["breakdown", "--by", "project", "--db", str(db)]).output
    box_lines = [line for line in output.splitlines() if line[:1] in "+|"]
    assert len(box_lines) > 5
    assert len({len(line) for line in box_lines}) == 1


def test_the_entry_point_escapes_it_on_a_real_stream(db):
    """The same on the process's own stdout, as `heartline breakdown > out.txt` has on Windows."""
    script = "import sys; from heartline.cli import app; sys.argv[0] = 'heartline'; app()"
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0", "COLUMNS": "200"}
    done = subprocess.run(
        [sys.executable, "-c", script, "breakdown", "--by", "project", "--db", str(db)],
        env=env,
        capture_output=True,
        check=False,
    )
    text = done.stdout.decode("cp1252")
    assert done.returncode == 0, done.stderr.decode("cp1252", "replace")
    assert "\\U0001f680 launch" in text
    assert "café" in text
