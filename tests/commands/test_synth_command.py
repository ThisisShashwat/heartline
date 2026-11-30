"""`heartline synth`: a synthetic export from the command line (backlog T059)."""

import json
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.flags.rules import all_flags

runner = CliRunner(env={"COLUMNS": "200"})


def synth(*args):
    return runner.invoke(app, ["synth", *args])


def fails(result, *words):
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert result.exit_code == 1, result.output
    assert result.output.startswith("error:")
    for word in words:
        assert word in result.output


def test_it_writes_the_file_and_says_it_is_synthetic(tmp_path):
    out = tmp_path / "s.json"
    result = synth("--out", str(out), "--days", "3")
    assert result.exit_code == 0, result.output
    assert "wrote 600 synthetic heartbeats" in result.output
    assert "profile human" in result.output
    assert "This file is synthetic" in result.output
    info = json.loads(out.read_text(encoding="utf-8"))["export_info"]
    assert info["total_heartbeats"] == 600
    assert info["synthetic"]["seed"] == 0  # the default
    assert info["synthetic"]["start_date"] == "2024-01-01"


def test_the_options_reach_the_file(tmp_path):
    out = tmp_path / "s.json"
    result = synth("--out", str(out), "--days", "4", "--seed", "9", "--start", "2024-02-05")
    assert result.exit_code == 0, result.output
    synthetic = json.loads(out.read_text(encoding="utf-8"))["export_info"]["synthetic"]
    assert (synthetic["days"], synthetic["seed"], synthetic["start_date"]) == (4, 9, "2024-02-05")


def test_the_same_options_write_the_same_bytes(tmp_path):
    first, second = tmp_path / "a.json", tmp_path / "b.json"
    assert synth("--out", str(first), "--days", "3", "--seed", "4").exit_code == 0
    assert synth("--out", str(second), "--days", "3", "--seed", "4").exit_code == 0
    assert first.read_bytes() == second.read_bytes()


def test_the_file_imports_as_synthetic_with_the_real_command(tmp_path):
    out, db = tmp_path / "s.json", tmp_path / "x.duckdb"
    assert synth("--out", str(out), "--days", "3").exit_code == 0
    imported = runner.invoke(app, ["import", str(out), "--subject", "synth", "--db", str(db)])
    assert imported.exit_code == 0, imported.output
    assert "synthetic" in imported.output
    with duckdb.connect(str(db), read_only=True) as con:
        formats = con.execute("SELECT source_format, count(*) FROM heartbeats GROUP BY 1")
        assert formats.fetchall() == [("synthetic", 600)]


def test_no_flag_fires_on_the_human_profile(tmp_path):
    # Two weeks of seed 0, imported and run through the ten flags: a person at an editor is not
    # evidence of anything. The 120 s plugin throttle puts many gaps just above Hackatime's cap,
    # but far from the half of a session's gaps in (120, 130] s that `gaps_just_above_cap` wants.
    out, db = tmp_path / "s.json", tmp_path / "x.duckdb"
    assert synth("--out", str(out), "--days", "14").exit_code == 0
    assert (
        runner.invoke(app, ["import", str(out), "--subject", "s", "--db", str(db)]).exit_code == 0
    )
    result = runner.invoke(app, ["flags", "--json", "--db", str(db)])
    assert result.exit_code == 0, result.output
    found = {flag["id"]: flag["evidence_count"] for flag in json.loads(result.output)["flags"]}
    assert len(found) == len(all_flags())
    assert set(found.values()) == {0}, found


def test_an_existing_file_is_kept_unless_overwrite_is_given(tmp_path):
    out = tmp_path / "s.json"
    out.write_text("keep me", encoding="utf-8")
    fails(synth("--out", str(out), "--days", "2"), "exists; pass --overwrite")
    assert out.read_text(encoding="utf-8") == "keep me"
    assert synth("--out", str(out), "--days", "2", "--overwrite").exit_code == 0
    assert "export_info" in out.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--profile", "robot"], "unknown profile 'robot', expected one of: human"),
        (["--days", "0"], "days must be from 1 to 3650"),
        (["--days", "99999"], "days must be from 1 to 3650"),
        (["--start", "yesterday"], "--start must be a date such as 2024-01-01"),
        (["--start", "2033-05-17", "--days", "5"], "leave the times heartline reads"),
    ],
)
def test_a_wrong_choice_is_an_error_line_and_writes_nothing(tmp_path, args, message):
    out = tmp_path / "s.json"
    fails(synth("--out", str(out), *args), message)
    assert not out.exists()


def test_a_missing_folder_is_an_error(tmp_path):
    fails(synth("--out", str(Path(tmp_path) / "no" / "s.json")), "no directory")


def test_the_help_says_what_it_is():
    result = synth("--help")
    assert result.exit_code == 0
    assert "synthetic" in result.output.lower()
    assert "--seed" in result.output
