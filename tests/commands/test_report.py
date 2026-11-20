"""`heartline report` through the CLI (T070), on the synthetic day (docs/examples) under `me`.

The file the command writes is what `render_markdown` gives for the report `build_report` builds
with the same options (the renderer and its golden are tested in tests/report), so these tests are
about the command: where it writes, what it refuses and that an error leaves nothing behind.
"""

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.markdown import render_markdown
from heartline.report.model import as_dict
from heartline.store.connect import connect

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
runner = CliRunner(env={"COLUMNS": "200"})


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("report") / "day.duckdb"
    result = runner.invoke(app, ["import", str(DAY), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def report(db, *args):
    return runner.invoke(app, ["report", *args, "--db", str(db)])


def library(db, params=None, **options):
    with connect(db, read_only=True) as con:
        return build_report(con, None, params or EngineParams(), **options)


def test_it_writes_the_markdown_of_the_report_into_a_folder_as_report_md(db, tmp_path):
    result = report(db, "--out", str(tmp_path))
    assert result.exit_code == 0, result.output
    assert f"wrote {tmp_path / 'report.md'}" in result.output.replace("\n", "")
    written = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert written == render_markdown(library(db))
    assert written.startswith("# Report for me\n\n> **Raw report.**")


def test_it_writes_to_the_md_file_named_with_unix_line_ends(db, tmp_path):
    target = tmp_path / "mine.md"
    assert report(db, "--out", str(target)).exit_code == 0
    assert b"\r" not in target.read_bytes()


def test_a_second_run_gives_the_same_bytes(db, tmp_path):
    target = tmp_path / "r.md"
    report(db, "--out", str(target))
    first = target.read_bytes()
    assert report(db, "--out", str(target), "--overwrite").exit_code == 0
    assert target.read_bytes() == first


def test_an_existing_file_is_refused_without_overwrite_and_left_alone(db, tmp_path):
    target = tmp_path / "r.md"
    target.write_text("mine", encoding="utf-8")
    result = report(db, "--out", str(target))
    assert result.exit_code == 1
    assert f"error: {target} exists; pass --overwrite to replace it" in result.output
    assert target.read_text(encoding="utf-8") == "mine"
    assert report(db, "--out", str(target), "--overwrite").exit_code == 0
    assert target.read_text(encoding="utf-8").startswith("# Report")


def test_a_report_md_already_in_the_folder_counts_as_an_existing_file(db, tmp_path):
    (tmp_path / "report.md").write_text("mine", encoding="utf-8")
    result = report(db, "--out", str(tmp_path))
    assert result.exit_code == 1
    assert "exists; pass --overwrite" in result.output


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("report.txt", "--out must be a .md file or an existing folder"),
        ("missing/report.md", "does not exist"),
    ],
)
def test_a_destination_that_makes_no_sense_is_one_error_line_and_nothing_is_written(
    db, tmp_path, name, message
):
    result = report(db, "--out", str(tmp_path / name))
    assert result.exit_code == 1
    assert [line for line in result.output.splitlines() if line.startswith("error:")]
    assert message in result.output
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--subject", "you"], "no heartbeats for subject 'you'"),
        (["--tz", "Mars/Olympus"], "unknown time zone 'Mars/Olympus'"),
        (["--scope", "nope"], "unknown scope 'nope'"),
        (["--since", "yesterday-ish"], "--since"),
    ],
)
def test_a_wrong_choice_is_one_error_line_with_status_one_and_no_file(db, tmp_path, args, message):
    result = report(db, "--out", str(tmp_path / "r.md"), *args)
    assert result.exit_code in (1, 2)
    assert message in result.output
    assert not (tmp_path / "r.md").exists()
    assert result.output.count("error:") <= 1


def test_with_no_out_and_no_json_it_says_what_to_pass(db):
    result = report(db)
    assert result.exit_code == 1
    assert "error: pass --out PATH to write the report, or --json to print it" in result.output


def test_json_prints_the_report_and_writes_no_file(db, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = report(db, "--json")
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data == as_dict(library(db))
    assert data["schema"] == "heartline.report/1"
    assert list(tmp_path.iterdir()) == []


def test_json_and_out_together_do_both(db, tmp_path):
    result = report(db, "--json", "--out", str(tmp_path))
    assert json.loads(result.output.split("wrote ")[0])["schema"] == "heartline.report/1"
    assert (tmp_path / "report.md").exists()


def test_a_project_named_goes_first_and_one_with_no_heartbeat_is_said_so(db, tmp_path):
    target = tmp_path / "r.md"
    result = report(db, "--out", str(target), "--project", "demo", "--project", "nope")
    assert result.exit_code == 0, result.output
    text = target.read_text(encoding="utf-8")
    assert "Named first: demo, nope." in text
    assert "No heartbeat has: nope." in text


def test_the_options_reach_the_report(db, tmp_path):
    target = tmp_path / "r.md"
    options = ["--tz", "Asia/Kolkata", "--scope", "coding_only", "--threshold", "120"]
    options += ["--since", "2023-11-14T09:30:00+00:00", "--limit", "3", "--as-of", "2023-11-20"]
    assert report(db, "--out", str(target), *options).exit_code == 0
    params = EngineParams(
        tz="Asia/Kolkata", scope="coding_only", window=(1699954200.0, float("inf"))
    )
    expected = library(db, params, threshold=120.0, limit=3, as_of=1700418600.0)
    assert target.read_text(encoding="utf-8") == render_markdown(expected)


def test_a_config_file_gives_the_flag_thresholds_and_the_session_threshold(db, tmp_path):
    config = tmp_path / "heartline.toml"
    config.write_text(
        "[sessions]\nthreshold_s = 600\n\n[flags.future_time]\ntolerance_s = 99\n", encoding="utf-8"
    )
    result = report(db, "--json", "--config", str(config))
    data = json.loads(result.output)
    assert data["sessions"]["threshold_s"] == 600.0
    future = next(f for f in data["flags"]["flags"] if f["id"] == "future_time")
    assert future["settings"] == {"tolerance_s": 99.0}


def test_the_summary_is_the_first_paragraph_after_the_banner_and_short(db, tmp_path):
    report(db, "--out", str(tmp_path))
    paragraphs = (tmp_path / "report.md").read_text(encoding="utf-8").split("\n\n")
    assert len(paragraphs[2].split()) <= 120
    assert re.match(r"\d", paragraphs[2])
