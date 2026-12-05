"""A window with one end given is a window: every command that prints JSON prints it.

The engines hold an infinity for the end that was not given, and JSON has none. `report --all` died
with an OverflowError on it and `cohort table --json` with a validation error, because a unit test
had passed `None` (what nothing passes) or no window at all. This runs every command that takes
`--since` and `--until` and prints a document, with each end alone.
"""

import json

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.schemas.registry import ENTRIES

runner = CliRunner()
NINE = 1_699_952_400  # 2023-11-14 09:00:00Z
SCHEMAS = {entry.schema: entry for entry in ENTRIES}

COMMANDS = [
    ["sessions"],
    ["gaps"],
    ["breakdown"],
    ["durations"],
    ["durations", "compare", "hackatime", "wakatime"],
    ["flags"],
    ["report"],
    ["cohort", "table"],
    ["cohort", "outliers"],
    ["cohort", "flags"],
]
ENDS = {"since": ["--since", "2023-11-14"], "until": ["--until", "2023-11-15"]}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    """Two subjects of a day each, so that the commands that compare subjects have a cohort."""
    folder = tmp_path_factory.mktemp("sided")
    path = folder / "sided.duckdb"
    for subject in ("one", "two"):
        rows = [
            {"time": NINE + 30 * n, "entity": "/src/a.py", "type": "file", "project": subject}
            for n in range(20)
        ]
        source = folder / f"{subject}.json"
        source.write_text(json.dumps(rows), encoding="utf-8")
        result = runner.invoke(
            app, ["import", str(source), "--subject", subject, "--db", str(path)]
        )
        assert result.exit_code == 0, result.output
    return path


@pytest.mark.parametrize("end", ENDS)
@pytest.mark.parametrize("command", COMMANDS, ids=lambda command: " ".join(command))
def test_a_window_with_one_end_prints_its_document(db, command, end):
    subject = [] if command[0] == "cohort" else ["--subject", "one"]
    result = runner.invoke(app, [*command, *ENDS[end], *subject, "--json", "--db", str(db)])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["schema"] in SCHEMAS


@pytest.mark.parametrize("end", ENDS)
def test_the_cohort_table_file_says_which_end_is_open(db, tmp_path, end):
    out = tmp_path / "table.json"
    result = runner.invoke(app, ["cohort", "table", *ENDS[end], "--out", str(out), "--db", str(db)])
    assert result.exit_code == 0, result.output
    window = json.loads(out.read_text(encoding="utf-8"))["window"]
    assert [bound is None for bound in window] == (
        [False, True] if end == "since" else [True, False]
    )


@pytest.mark.parametrize("end", ENDS)
def test_report_of_every_subject_takes_one_end(db, tmp_path, end):
    out = tmp_path / "all"
    result = runner.invoke(
        app, ["report", "--all", *ENDS[end], "--format", "md", "--out", str(out), "--db", str(db)]
    )
    assert result.exit_code == 0, result.output
    assert (out / "index.md").is_file()
