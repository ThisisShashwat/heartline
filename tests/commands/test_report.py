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
from heartline.report.html import render_html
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


def test_it_writes_both_files_of_the_report_into_a_folder_as_report_md_and_report_html(
    db, tmp_path
):
    result = report(db, "--out", str(tmp_path))
    assert result.exit_code == 0, result.output
    shown = result.output.replace("\n", "")
    assert f"wrote {tmp_path / 'report.md'}" in shown
    assert f"wrote {tmp_path / 'report.html'}" in shown
    written = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert written == render_markdown(library(db))
    assert written.startswith("# Report for me\n\n> **Raw report.**")
    page = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert page == render_html(library(db))
    assert page.startswith("<!doctype html>\n<html lang=")


@pytest.mark.parametrize("name", ["mine.md", "mine.html"])
def test_a_file_named_gives_both_files_the_same_stem(db, tmp_path, name):
    assert report(db, "--out", str(tmp_path / name)).exit_code == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["mine.html", "mine.md"]


def test_a_stem_with_a_dot_in_it_keeps_it(db, tmp_path):
    assert report(db, "--out", str(tmp_path / "my.report.md")).exit_code == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["my.report.html", "my.report.md"]


def test_one_format_writes_one_file(db, tmp_path):
    assert report(db, "--out", str(tmp_path), "--format", "html").exit_code == 0
    assert [p.name for p in tmp_path.iterdir()] == ["report.html"]
    assert report(db, "--out", str(tmp_path / "x.md"), "--format", "md").exit_code == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["report.html", "x.md"]


def test_it_writes_with_unix_line_ends(db, tmp_path):
    assert report(db, "--out", str(tmp_path)).exit_code == 0
    for name in ("report.md", "report.html"):
        assert b"\r" not in (tmp_path / name).read_bytes()


def test_a_second_run_gives_the_same_bytes(db, tmp_path):
    report(db, "--out", str(tmp_path / "r.md"))
    first = [(tmp_path / name).read_bytes() for name in ("r.md", "r.html")]
    assert report(db, "--out", str(tmp_path / "r.md"), "--overwrite").exit_code == 0
    assert [(tmp_path / name).read_bytes() for name in ("r.md", "r.html")] == first


def test_an_existing_file_is_refused_without_overwrite_and_left_alone(db, tmp_path):
    target = tmp_path / "r.md"
    target.write_text("mine", encoding="utf-8")
    result = report(db, "--out", str(target), "--format", "md")
    assert result.exit_code == 1
    assert f"error: {target} exists; pass --overwrite to replace it" in result.output
    assert target.read_text(encoding="utf-8") == "mine"
    assert report(db, "--out", str(target), "--format", "md", "--overwrite").exit_code == 0
    assert target.read_text(encoding="utf-8").startswith("# Report")


def test_one_file_that_exists_stops_both_from_being_written(db, tmp_path):
    (tmp_path / "r.html").write_text("mine", encoding="utf-8")
    result = report(db, "--out", str(tmp_path / "r.md"))
    assert result.exit_code == 1
    assert f"{tmp_path / 'r.html'} exists; pass --overwrite" in result.output
    assert [p.name for p in tmp_path.iterdir()] == ["r.html"]
    assert (tmp_path / "r.html").read_text(encoding="utf-8") == "mine"


def test_a_report_md_already_in_the_folder_counts_as_an_existing_file(db, tmp_path):
    (tmp_path / "report.md").write_text("mine", encoding="utf-8")
    result = report(db, "--out", str(tmp_path))
    assert result.exit_code == 1
    assert "exists; pass --overwrite" in result.output
    assert [p.name for p in tmp_path.iterdir()] == ["report.md"]


@pytest.mark.parametrize(
    ("name", "options", "message"),
    [
        ("report.txt", [], "--out must be a .md or .html file or an existing folder"),
        ("report.html", ["--format", "md"], "--out must be a .md file or an existing folder"),
        ("report.md", ["--format", "html"], "--out must be a .html file or an existing folder"),
        ("missing/report.md", [], "does not exist"),
        ("report.md", ["--format", "pdf"], "unknown format 'pdf': choose html, md or both"),
    ],
)
def test_a_destination_that_makes_no_sense_is_one_error_line_and_nothing_is_written(
    db, tmp_path, name, options, message
):
    result = report(db, "--out", str(tmp_path / name), *options)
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
    assert sorted(p.name for p in tmp_path.iterdir()) == ["report.html", "report.md"]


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
    assert (tmp_path / "r.html").read_text(encoding="utf-8") == render_html(expected)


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
