"""`heartline features export`: redacted unless `--raw` (backlog T057).

The database is the one of tests/commands/test_features.py: subject `me`, 09:00:00 UTC on
14 November 2023, heartbeats at 0, 30 and 90 s and one at 3,600 s, so two sessions. The first is
inside run `20231114T085955Z` of tests/fixtures/runs once the runs are loaded.
"""

import json
from contextlib import closing
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from factories import heartbeat
from features.evaluation import NINE
from heartline.cli import app
from heartline.privacy.export import WEEK_S
from heartline.privacy.pseudonymize import Pseudonymizer
from heartline.privacy.salt import read_salt, salt_id
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

RUNS = Path(__file__).parents[1] / "fixtures" / "runs" / "runs.jsonl"
FIRST_RUN = "20231114T085955Z"

runner = CliRunner(env={"COLUMNS": "250"})


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "f.duckdb"
    with closing(connect(path)) as con:
        migrate(con)
        import_id = create_import(con, "me", "hackatime-export")
        rows = [
            heartbeat(time=NINE + at + 0.5, entity=f"/f{n}.py")
            for n, at in enumerate((0, 30, 90, 3600))
        ]
        insert_batch(con, import_id, "me", rows)
    return path


@pytest.fixture
def workspace(db):
    assert runner.invoke(app, ["privacy", "init", "--db", str(db)]).exit_code == 0
    assert runner.invoke(app, ["runs", "load", str(RUNS), "--db", str(db)]).exit_code == 0
    return db


def export(db, out, *args):
    return runner.invoke(app, ["features", "export", str(out), *args, "--db", str(db)])


def rows(out: Path) -> list[dict]:
    with closing(duckdb.connect()) as con:
        found = con.sql(f"SELECT * FROM read_parquet('{out.as_posix()}') ORDER BY session_id")
        return [dict(zip(found.columns, row, strict=True)) for row in found.fetchall()]


def fails(result, *words):
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert result.exit_code == 1, result.output
    assert result.output.startswith("error:")
    for word in words:
        assert word in result.output


class TestRedacted:
    def test_the_default_is_a_redacted_file_and_a_report(self, workspace, tmp_path):
        out = tmp_path / "features.parquet"
        result = export(workspace, out)
        assert result.exit_code == 0, result.output
        salt = read_salt(tmp_path / "heartline.salt")
        assert "wrote 2 sessions of subject-" in result.output
        assert f"redacted, salt id {salt_id(salt)}" in result.output
        assert f"report: {tmp_path / 'features.parquet.report.json'}" in result.output
        assert "not redacted" not in result.output
        found = rows(out)
        assert {r["subject"] for r in found} == {Pseudonymizer(salt).whole("subject", "me")}
        assert [r["heartbeats"] for r in found] == [3, 1]
        report = json.loads((tmp_path / "features.parquet.report.json").read_text(encoding="utf-8"))
        assert (report["kind"], report["rows"], report["redacted"]) == ("features", 2, True)
        assert report["salt_id"] == salt_id(salt)

    def test_a_subject_label_replaces_the_pseudonym(self, workspace, tmp_path):
        out = tmp_path / "features.parquet"
        result = export(workspace, out, "--subject-label", "person-7")
        assert result.exit_code == 0, result.output
        assert {r["subject"] for r in rows(out)} == {"person-7"}

    def test_the_times_follow_the_options_and_the_output_does_not_say_by_how_much(
        self, workspace, tmp_path
    ):
        plain, moved = tmp_path / "plain.parquet", tmp_path / "moved.parquet"
        assert export(workspace, plain).exit_code == 0
        result = export(workspace, moved, "--shift-weeks", "3", "--whole-seconds")
        assert result.exit_code == 0, result.output
        assert "times shifted and truncated" in result.output
        assert "3 weeks" not in result.output
        # The first session starts at 09:00:00.5 and the second at 10:00:00.5, cut to whole
        # seconds and three weeks on.
        assert [r["start_time"] for r in rows(moved)] == [
            NINE + 3 * WEEK_S,
            NINE + 3600 + 3 * WEEK_S,
        ]
        assert rows(plain)[0]["start_time"] == NINE + 0.5

    def test_runs_gives_pseudonymous_run_ids_and_keeps_the_labels(self, workspace, tmp_path):
        out = tmp_path / "labelled.parquet"
        result = export(workspace, out, "--runs")
        assert result.exit_code == 0, result.output
        salt = read_salt(tmp_path / "heartline.salt")
        (row,) = rows(out)
        assert row["run_id"] == Pseudonymizer(salt).whole("run_id", FIRST_RUN)
        assert row["run_id"].startswith("run-")
        assert (row["label"], row["wakatime_cli"]) == ("autonomous", "v2.28.4")

    def test_the_salt_comes_from_the_option(self, workspace, tmp_path):
        other = tmp_path / "elsewhere.salt"
        assert runner.invoke(app, ["privacy", "init", "--salt-file", str(other)]).exit_code == 0
        out = tmp_path / "features.parquet"
        assert export(workspace, out, "--salt-file", str(other)).exit_code == 0
        subject = Pseudonymizer(read_salt(other)).whole("subject", "me")
        assert {r["subject"] for r in rows(out)} == {subject}


class TestRaw:
    def test_raw_writes_the_table_as_stored_and_says_so(self, db, tmp_path):
        out = tmp_path / "features.parquet"
        result = export(db, out, "--raw")
        assert result.exit_code == 0, result.output
        assert "wrote 2 sessions of me with" in result.output
        assert "This file is not redacted" in result.output
        assert {r["subject"] for r in rows(out)} == {"me"}
        assert rows(out)[0]["start_time"] == NINE + 0.5
        assert not (tmp_path / "features.parquet.report.json").exists()

    @pytest.mark.parametrize(
        "option", [["--shift-weeks", "1"], ["--whole-seconds"], ["--subject-label", "x"]]
    )
    def test_raw_takes_none_of_the_redaction_options(self, db, tmp_path, option):
        out = tmp_path / "features.parquet"
        fails(export(db, out, "--raw", *option), "apply to a redacted export, not to --raw")
        assert not out.exists()


class TestRefusals:
    def test_no_salt_is_an_error_that_says_what_to_run(self, db, tmp_path):
        out = tmp_path / "features.parquet"
        fails(export(db, out), "no salt at", "heartline privacy init")
        assert not out.exists()

    def test_an_existing_report_is_refused_and_left_alone(self, workspace, tmp_path):
        out = tmp_path / "features.parquet"
        report = tmp_path / "features.parquet.report.json"
        report.write_text("keep me", encoding="utf-8")
        fails(export(workspace, out), "exists; pass --overwrite")
        assert report.read_text(encoding="utf-8") == "keep me"
        assert not out.exists()
        assert export(workspace, out, "--overwrite").exit_code == 0
        assert json.loads(report.read_text(encoding="utf-8"))["kind"] == "features"

    def test_a_shift_out_of_the_band_writes_nothing(self, workspace, tmp_path):
        out = tmp_path / "features.parquet"
        fails(export(workspace, out, "--shift-weeks", "5000"), "outside the times heartline reads")
        assert not out.exists()
        assert not (tmp_path / "features.parquet.report.json").exists()

    def test_the_scan_ran_and_found_nothing(self, workspace, tmp_path):
        # What it can find in a feature table is tested in tests/privacy/test_sessions.py; here
        # the report shows that the command's export went through it.
        assert export(workspace, tmp_path / "features.parquet").exit_code == 0
        report = json.loads((tmp_path / "features.parquet.report.json").read_text(encoding="utf-8"))
        assert report["scan"]["hits"] == 0
        assert report["scan"]["values_checked"] > 0
