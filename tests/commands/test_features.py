"""`heartline features export` through the CLI.

The database has one subject, `me`, with the heartbeats of tests/features/test_export.py: 09:00:00
UTC on Tuesday 14 November 2023, three heartbeats at 0, 30 and 90 s (a session of 90 s) and one at
3,600 s (a session of one instant), so two sessions at the default threshold. 09:00 UTC is 14:30 in
Asia/Kolkata.
"""

from contextlib import closing
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from factories import heartbeat
from features.evaluation import NINE
from heartline.cli import app
from heartline.features.assemble import META_COLUMNS
from heartline.features.groups import all_features
from heartline.features.labels import LABEL_COLUMNS
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

runner = CliRunner(env={"COLUMNS": "250"})


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("features") / "f.duckdb"
    with closing(connect(path)) as con:
        migrate(con)
        import_id = create_import(con, "me", "hackatime-export")
        rows = [
            heartbeat(time=NINE + at, entity=f"/f{n}.py") for n, at in enumerate((0, 30, 90, 3600))
        ]
        insert_batch(con, import_id, "me", rows)
    return path


def export(db, out, *args):
    """The raw export: these tests are about the table, the redacted one has its own file
    (test_features_redacted.py)."""
    return runner.invoke(app, ["features", "export", str(out), "--raw", *args, "--db", str(db)])


def first_row(out):
    with closing(duckdb.connect()) as con:
        columns = con.sql(f"SELECT * FROM read_parquet('{out.as_posix()}') ORDER BY session_id")
        return dict(zip(columns.columns, columns.fetchall()[0], strict=True))


def test_it_writes_the_file_and_says_what_it_wrote(db, tmp_path):
    out = tmp_path / "features.parquet"
    result = export(db, out)
    assert result.exit_code == 0, result.output
    assert f"wrote 2 sessions of me with {len(all_features())} features to" in result.output
    assert "feature_version" in result.output
    assert "This file is not redacted" in result.output
    row = first_row(out)
    assert (row["heartbeats"], row["wall_s"], row["start_hour_local"]) == (3, 90.0, 9.0)


def test_the_zone_decides_the_time_of_day_features(db, tmp_path):
    out = tmp_path / "kolkata.parquet"
    assert export(db, out, "--tz", "Asia/Kolkata").exit_code == 0
    assert first_row(out)["start_hour_local"] == 14.5


def test_the_threshold_decides_the_sessions(db, tmp_path):
    out = tmp_path / "split.parquet"
    result = export(db, out, "--threshold", "30")
    assert "wrote 3 sessions of me" in result.output  # the gap of 60 s splits the first one


def test_a_window_narrows_the_heartbeats(db, tmp_path):
    out = tmp_path / "window.parquet"
    result = export(db, out, "--since", str(NINE + 3000))
    assert "wrote 1 sessions of me" in result.output


def test_a_file_that_exists_is_kept_unless_overwrite_is_given(db, tmp_path):
    out = tmp_path / "features.parquet"
    out.write_bytes(b"keep me")
    refused = export(db, out)
    assert refused.exit_code == 1
    assert "exists; pass --overwrite" in refused.output
    assert out.read_bytes() == b"keep me"
    assert export(db, out, "--overwrite").exit_code == 0
    assert first_row(out)["heartbeats"] == 3


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--subject", "you"], "no heartbeats for subject 'you'"),
        (["--tz", "Mars/Olympus"], "unknown time zone 'Mars/Olympus'"),
        (["--scope", "nope"], "unknown scope 'nope'"),
        (["--threshold", "0"], "the session threshold must be a positive number"),
    ],
)
def test_a_wrong_choice_is_a_plain_error_with_status_one_and_no_file(db, tmp_path, args, message):
    out = tmp_path / "never.parquet"
    result = export(db, out, *args)
    assert result.exit_code == 1
    assert f"error: {message}" in result.output
    assert not out.exists()


RUNS = Path(__file__).parents[1] / "fixtures" / "runs" / "runs.jsonl"


@pytest.fixture(scope="module")
def db_with_runs(db, tmp_path_factory):
    # Run 001 of the fixture is [09:00, 10:00) and holds the first three heartbeats, which are a
    # session of 90 s. The heartbeat at 10:00:00 is outside it, and runs 002 to 004 have none.
    path = tmp_path_factory.mktemp("labelled") / "f.duckdb"
    path.write_bytes(db.read_bytes())
    loaded = runner.invoke(app, ["runs", "load", str(RUNS), "--db", str(path)])
    assert loaded.exit_code == 0, loaded.output
    return path


def test_runs_labels_the_sessions_with_the_run(db_with_runs, tmp_path):
    out = tmp_path / "labelled.parquet"
    result = export(db_with_runs, out, "--runs")
    assert result.exit_code == 0, result.output
    assert "wrote 1 sessions of me" in result.output
    assert "labelled by 4 saved runs" in result.output
    row = first_row(out)
    assert (row["run_id"], row["label"], row["wakatime_cli"]) == (
        "20231114T085955Z",
        "autonomous",
        "v2.28.4",
    )
    assert (row["session_id"], row["heartbeats"], row["wall_s"]) == (0, 3, 90.0)
    assert list(row)[:9] == [
        *META_COLUMNS,
        *LABEL_COLUMNS,
    ]


def test_without_runs_the_sessions_are_not_labelled(db_with_runs, tmp_path):
    out = tmp_path / "plain.parquet"
    assert export(db_with_runs, out).exit_code == 0
    assert "run_id" not in first_row(out)


def test_runs_with_none_saved_says_how_to_save_them(db, tmp_path):
    out = tmp_path / "never.parquet"
    result = export(db, out, "--runs")
    assert result.exit_code == 1
    assert "no runs to label with: run `heartline runs load" in result.output
    assert not out.exists()


def test_runs_with_a_window_that_holds_no_run_is_a_plain_error(db_with_runs, tmp_path):
    out = tmp_path / "never.parquet"
    result = export(db_with_runs, out, "--runs", "--since", "2023-11-15")
    assert result.exit_code == 1
    assert "leaves no run to label" in result.output
    assert not out.exists()


def test_a_missing_database_is_a_plain_error(tmp_path):
    result = export(tmp_path / "nope.duckdb", tmp_path / "f.parquet")
    assert result.exit_code == 1
    assert "no database at" in result.output
