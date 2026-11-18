"""`heartline privacy export`: redacted unless `--raw`, and nothing written when it cannot be."""

import json
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.privacy.salt import read_salt, salt_id

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"

runner = CliRunner()


def export(*args, env=None):
    return CliRunner(env=env).invoke(app, ["privacy", "export", *args])


def read(path: Path, columns: str) -> list[tuple]:
    with duckdb.connect() as con:
        sql = f"SELECT {columns} FROM read_parquet('{path.as_posix()}') ORDER BY time, seq"
        return con.execute(sql).fetchall()


@pytest.fixture
def imported(tmp_path):
    """The synthetic day under `demo` (11 heartbeats), with no salt yet."""
    db = tmp_path / "x.duckdb"
    args = ["import", str(DAY), "--subject", "demo", "--db", str(db)]
    assert runner.invoke(app, args).exit_code == 0
    return db


@pytest.fixture
def workspace(imported):
    assert runner.invoke(app, ["privacy", "init", "--db", str(imported)]).exit_code == 0
    return imported


class TestRedacted:
    def test_the_default_is_a_redacted_parquet_file_and_a_report(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        result = export(str(out), "--db", str(workspace))
        assert result.exit_code == 0, result.output
        salt = read_salt(tmp_path / "heartline.salt")
        assert "wrote 11 heartbeats" in result.output
        assert f"salt id {salt_id(salt)}" in result.output
        assert str(tmp_path / "out.parquet.report.json") in result.output
        assert (tmp_path / "out.parquet.report.json").is_file()
        entities = {entity for (entity,) in read(out, "entity")}
        assert len(entities) == 3  # app.py, models.py and views.py
        assert all(e.startswith("/seg-") and e.endswith(".py") for e in entities)
        projects = {p for (p,) in read(out, "project")}
        assert len(projects) == 1
        assert projects.pop().startswith("proj-")
        assert all(s.startswith("subject-") for (s,) in read(out, "subject"))

    def test_no_name_from_the_database_is_in_the_file(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        assert export(str(out), "--db", str(workspace)).exit_code == 0
        data = out.read_bytes()
        for name in (b"demo", b"app.py", b"models", b"views", b"/src"):
            assert name not in data

    def test_json_is_chosen_by_the_name(self, workspace, tmp_path):
        out = tmp_path / "out.json"
        assert export(str(out), "--db", str(workspace)).exit_code == 0
        rows = json.loads(out.read_text(encoding="utf-8"))
        assert len(rows) == 11
        assert all(row["project"].startswith("proj-") for row in rows)

    def test_a_subject_label_replaces_the_pseudonym(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        result = export(str(out), "--db", str(workspace), "--subject-label", "run-0042")
        assert result.exit_code == 0, result.output
        assert {s for (s,) in read(out, "subject")} == {"run-0042"}
        assert "of run-0042" in result.output

    def test_the_subject_option_before_the_command_is_used(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        args = ["--db", str(workspace), "--subject", "demo", "privacy", "export", str(out)]
        assert runner.invoke(app, args).exit_code == 0

    def test_kept_branches_come_from_the_options(self, tmp_path):
        branches = tmp_path / "heartbeats.json"
        rows = [
            {"time": 1699952400.0 + n, "entity": "/a.py", "type": "file", "branch": name}
            for n, name in enumerate(["main", "release/1.0", "feature/acme"])
        ]
        branches.write_text(json.dumps(rows), encoding="utf-8")
        db = tmp_path / "b.duckdb"
        assert runner.invoke(app, ["import", str(branches), "--db", str(db)]).exit_code == 0
        assert runner.invoke(app, ["privacy", "init", "--db", str(db)]).exit_code == 0
        out = tmp_path / "out.parquet"
        result = export(str(out), "--db", str(db), "--keep-branch", "release/1.0")
        assert result.exit_code == 0, result.output
        names = [b for (b,) in read(out, "branch")]
        assert names[0] == "main"
        assert names[1] == "release/1.0"
        assert names[2].startswith("br-")

    def test_the_salt_comes_from_the_option_or_the_environment(self, imported, tmp_path):
        salt_file = tmp_path / "other.salt"
        init = ["privacy", "init", "--salt-file", str(salt_file), "--db", str(imported)]
        assert runner.invoke(app, init).exit_code == 0
        one, two = tmp_path / "one.parquet", tmp_path / "two.parquet"
        assert export(str(one), "--db", str(imported), "--salt-file", str(salt_file)).exit_code == 0
        env = {"HEARTLINE_SALT_FILE": str(salt_file)}
        assert export(str(two), "--db", str(imported), env=env).exit_code == 0
        assert read(one, "entity, project") == read(two, "entity, project")

    def test_the_database_is_left_exactly_as_it_was(self, workspace, tmp_path):
        before = workspace.read_bytes()
        assert export(str(tmp_path / "out.parquet"), "--db", str(workspace)).exit_code == 0
        assert workspace.read_bytes() == before


class TestRaw:
    def test_raw_writes_what_is_stored_and_says_so(self, imported, tmp_path):
        out = tmp_path / "raw.parquet"
        result = export(str(out), "--db", str(imported), "--raw")
        assert result.exit_code == 0, result.output
        assert "warning: --raw writes unredacted identifiers" in result.output
        assert "wrote 11 heartbeats" in result.output
        assert {p for (p,) in read(out, "project")} == {"demo"}
        assert "/src/app.py" in {e for (e,) in read(out, "entity")}
        report = json.loads((tmp_path / "raw.parquet.report.json").read_text(encoding="utf-8"))
        assert report["redacted"] is False

    def test_raw_needs_no_salt(self, imported, tmp_path):
        assert not (tmp_path / "heartline.salt").exists()
        assert export(str(tmp_path / "raw.json"), "--db", str(imported), "--raw").exit_code == 0

    def test_a_redacted_export_says_it_is_not_raw_and_has_no_warning(self, workspace, tmp_path):
        result = export(str(tmp_path / "out.parquet"), "--db", str(workspace))
        assert "unredacted" not in result.output


def fails(result, *words):
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert result.exit_code == 1, result.output
    assert result.output.startswith("error:")
    for word in words:
        assert word in result.output


class TestRefusals:
    def test_no_salt_is_an_error_that_says_what_to_run(self, imported, tmp_path):
        out = tmp_path / "out.parquet"
        fails(export(str(out), "--db", str(imported)), "no salt at", "heartline privacy init")
        assert not out.exists()
        assert not (tmp_path / "out.parquet.report.json").exists()

    def test_a_file_that_is_not_a_salt(self, imported, tmp_path):
        (tmp_path / "heartline.salt").write_text("not hex", encoding="utf-8")
        fails(export(str(tmp_path / "out.parquet"), "--db", str(imported)), "not a heartline salt")

    def test_an_existing_file_is_refused_and_left_alone(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        out.write_text("mine", encoding="utf-8")
        fails(export(str(out), "--db", str(workspace)), "exists; pass --overwrite")
        assert out.read_text(encoding="utf-8") == "mine"
        assert export(str(out), "--db", str(workspace), "--overwrite").exit_code == 0
        assert len(read(out, "time")) == 11

    def test_a_name_that_is_neither_parquet_nor_json(self, workspace, tmp_path):
        fails(export(str(tmp_path / "out.csv"), "--db", str(workspace)), ".parquet or .json")

    def test_an_unknown_subject(self, workspace, tmp_path):
        result = export(str(tmp_path / "out.parquet"), "--db", str(workspace), "--subject", "x")
        fails(result, "no heartbeats for subject 'x'")

    def test_a_missing_database(self, tmp_path):
        fails(
            export(str(tmp_path / "out.parquet"), "--db", str(tmp_path / "no.duckdb")),
            "no database",
        )

    def test_a_missing_folder(self, workspace, tmp_path):
        fails(export(str(tmp_path / "no" / "out.parquet"), "--db", str(workspace)), "no directory")


class TestTheTimeOptions:
    WEEK = 7 * 24 * 3600

    def test_shift_weeks_moves_every_time_and_the_output_does_not_say_by_how_much(
        self, workspace, tmp_path
    ):
        plain, later = tmp_path / "plain.parquet", tmp_path / "later.parquet"
        assert export(str(plain), "--db", str(workspace)).exit_code == 0
        result = export(str(later), "--db", str(workspace), "--shift-weeks", "3")
        assert result.exit_code == 0, result.output
        assert "times shifted" in result.output
        assert "3 weeks" not in result.output
        moved = [t for (t,) in read(later, "time")]
        assert moved == [t + 3 * self.WEEK for (t,) in read(plain, "time")]
        report = json.loads((tmp_path / "later.parquet.report.json").read_text(encoding="utf-8"))
        assert report["options"]["times"] == {"shifted": True, "whole_seconds": False}

    def test_whole_seconds_cuts_every_time(self, workspace, tmp_path):
        plain, cut = tmp_path / "plain.parquet", tmp_path / "cut.parquet"
        assert export(str(plain), "--db", str(workspace)).exit_code == 0
        result = export(str(cut), "--db", str(workspace), "--whole-seconds")
        assert result.exit_code == 0, result.output
        assert "times truncated" in result.output
        assert [t for (t,) in read(cut, "time")] == [float(int(t)) for (t,) in read(plain, "time")]

    def test_both_options_say_both(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        result = export(str(out), "--db", str(workspace), "--shift-weeks", "-1", "--whole-seconds")
        assert result.exit_code == 0, result.output
        assert "times shifted and truncated" in result.output

    def test_without_options_the_output_says_nothing_of_the_times(self, workspace, tmp_path):
        result = export(str(tmp_path / "out.parquet"), "--db", str(workspace))
        assert "times" not in result.output.split("report:")[0]

    def test_a_shift_out_of_the_band_is_an_error_and_writes_nothing(self, workspace, tmp_path):
        out = tmp_path / "out.parquet"
        result = export(str(out), "--db", str(workspace), "--shift-weeks", "5000")
        fails(result, "outside the times heartline reads")
        assert not out.exists()
        assert not (tmp_path / "out.parquet.report.json").exists()

    @pytest.mark.parametrize("option", [["--shift-weeks", "1"], ["--whole-seconds"]])
    def test_raw_takes_neither(self, imported, tmp_path, option):
        fails(
            export(str(tmp_path / "out.parquet"), "--db", str(imported), "--raw", *option),
            "apply to a redacted export, not to --raw",
        )


def test_the_help_says_the_default_is_redacted():
    result = CliRunner(env={"COLUMNS": "200"}).invoke(app, ["privacy", "export", "--help"])
    assert result.exit_code == 0
    assert "redacted" in result.output
    assert "--raw" in result.output
