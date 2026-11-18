"""`heartline features export` through the CLI.

The database has one subject, `me`, with the heartbeats of tests/features/test_export.py: 09:00:00
UTC on Tuesday 14 November 2023, three heartbeats at 0, 30 and 90 s (a session of 90 s) and one at
3,600 s (a session of one instant), so two sessions at the default threshold. 09:00 UTC is 14:30 in
Asia/Kolkata.
"""

from contextlib import closing

import duckdb
import pytest
from typer.testing import CliRunner

from factories import heartbeat
from features.evaluation import NINE
from heartline.cli import app
from heartline.features.groups import all_features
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
    return runner.invoke(app, ["features", "export", str(out), *args, "--db", str(db)])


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


def test_a_missing_database_is_a_plain_error(tmp_path):
    result = export(tmp_path / "nope.duckdb", tmp_path / "f.parquet")
    assert result.exit_code == 1
    assert "no database at" in result.output
