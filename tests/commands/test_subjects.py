import json

import pytest
from typer.testing import CliRunner

from factories import EPOCH, heartbeat
from heartline.cli import app
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from jsondoc import unwrap

runner = CliRunner(env={"COLUMNS": "200"})


@pytest.fixture
def db(tmp_path):
    """Subject `me` with three heartbeats of project `alpha` (20 s apart) and two of `beta`."""
    path = tmp_path / "subjects.duckdb"
    rows = [
        heartbeat(time=EPOCH + 10, entity="/a/1.py", project="alpha"),
        heartbeat(time=EPOCH + 20, entity="/b/1.py", project="beta"),
        heartbeat(time=EPOCH + 30, entity="/a/2.py", project="alpha"),
        heartbeat(time=EPOCH + 50, entity="/a/3.py", project="alpha"),
        heartbeat(time=EPOCH + 60, entity="/b/2.py", project="beta"),
    ]
    with connect(path) as con:
        migrate(con)
        insert_batch(con, create_import(con, "me", "hackatime-export"), "me", rows)
    return path


def copy(db, *args):
    return runner.invoke(app, ["subjects", "copy", *args, "--db", str(db)])


ALPHA = ["--project", "alpha", "--from", "me", "--to", "alpha-only"]
ME = ["--subject", "me", "--json"]


def alpha(db, *extra):
    return copy(db, *ALPHA, *extra)


def counts(db):
    with connect(db, read_only=True) as con:
        return dict(con.execute("SELECT subject, count(*) FROM heartbeats GROUP BY 1").fetchall())


def test_it_copies_the_project_and_shows_what_it_did(db):
    result = alpha(db)
    assert result.exit_code == 0, result.output
    row = next(line for line in result.output.splitlines() if "alpha-only" in line)
    assert [cell.strip() for cell in row.strip("│ ").split("│")] == [
        "me",
        "alpha",
        "alpha-only",
        "3",
        "3",
        "0",
        "2023-11-14 22:13:30Z to 2023-11-14 22:14:10Z",
    ]
    assert counts(db) == {"me": 5, "alpha-only": 3}


def test_the_json_names_its_schema_and_carries_the_counts(db):
    document = unwrap(alpha(db, "--json").output, name="subjects-copy")
    assert document == {
        "source": "me",
        "target": "alpha-only",
        "project": "alpha",
        "import_id": document["import_id"],
        "read": 3,
        "inserted": 3,
        "duplicate": 0,
        "time_range": [EPOCH + 10, EPOCH + 50],
    }
    assert document["import_id"] > 1  # not the import of the source rows


def test_running_it_again_adds_nothing(db):
    alpha(db)
    document = unwrap(alpha(db, "--json").output)
    assert (document["read"], document["inserted"], document["duplicate"]) == (3, 0, 3)
    assert counts(db) == {"me": 5, "alpha-only": 3}


def test_the_copy_is_a_subject_every_command_reads(db):
    alpha(db)
    result = runner.invoke(
        app,
        [
            "durations",
            "--subject",
            "alpha-only",
            "--engine",
            "hackatime",
            "--json",
            "--db",
            str(db),
        ],
    )
    assert result.exit_code == 0, result.output
    total = unwrap(result.output)["total"]
    assert (total["heartbeats"], total["credited_s"]) == (3, 40.0)  # two gaps of 20 s inside


def credited_by_project(db, attribution):
    result = runner.invoke(
        app,
        ["breakdown", "--by", "project", "--attribution", attribution, *ME, "--db", str(db)],
    )
    assert result.exit_code == 0, result.output
    return {row["value"]: row["credited_s"] for row in unwrap(result.output)["rows"]}


def test_the_credit_of_the_copy_is_the_group_attribution_of_the_project(db):
    """Hackatime's per-project number measures gaps inside the project, which is what the copy has,
    and not the owner attribution, which gives a gap between two projects to the later one: the
    fixture's two readings of project alpha are 40 s and 30 s."""
    alpha(db)
    result = runner.invoke(app, ["durations", "--subject", "alpha-only", "--json", "--db", str(db)])
    copied = unwrap(result.output)["total"]["credited_s"]
    assert (
        credited_by_project(db, "group")["alpha"],
        credited_by_project(db, "owner")["alpha"],
    ) == (
        40.0,
        30.0,
    )
    assert copied == 40.0


def test_the_name_of_a_project_is_not_looked_up_loosely(db):
    result = copy(db, "--project", "ALPHA", "--from", "me", "--to", "x")
    assert result.exit_code == 1
    assert "error: subject 'me' has no heartbeats of project 'ALPHA'" in result.output
    assert counts(db) == {"me": 5}


def test_a_subject_with_no_rows_is_an_error_line(db):
    result = copy(db, "--project", "alpha", "--from", "nobody", "--to", "x")
    assert result.exit_code == 1
    assert "error: subject 'nobody' has no heartbeats of project 'alpha'" in result.output


def test_the_same_subject_twice_is_an_error_line(db):
    result = copy(db, "--project", "alpha", "--from", "me", "--to", "me")
    assert result.exit_code == 1
    assert "error: the source and the target are both 'me'" in result.output


def test_a_missing_database_is_not_made(tmp_path):
    missing = tmp_path / "nothing.duckdb"
    result = copy(missing, "--project", "alpha", "--from", "me", "--to", "x")
    assert result.exit_code == 1
    assert f"error: no database at {missing}. Run `heartline import` first." in result.output
    assert not missing.exists()


@pytest.mark.parametrize("left_out", ["--project", "--from", "--to"])
def test_every_option_but_the_database_is_required(db, left_out):
    options = {"--project": "alpha", "--from": "me", "--to": "x"}
    del options[left_out]
    result = copy(db, *(word for pair in options.items() for word in pair))
    assert result.exit_code == 2
    assert left_out in result.output


def test_the_roots_subject_does_not_stand_in_for_from(db):
    result = runner.invoke(
        app,
        ["--subject", "me", "subjects", "copy", "--project", "alpha", "--to", "x", "--db", str(db)],
    )
    assert result.exit_code == 2
    assert "--from" in result.output


def test_the_json_flag_before_the_command_applies(db):
    result = runner.invoke(
        app,
        ["--json", "--db", str(db), "subjects", "copy", *ALPHA],
    )
    assert json.loads(result.output)["schema"] == "heartline.subjects-copy/1"
