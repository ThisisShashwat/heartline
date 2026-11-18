"""`heartline transcripts predict` through the CLI, on the synthetic tree of
tests/fixtures/claude-transcripts/ (3 transcripts, 24 decoded lines, 2 malformed and 1 empty)."""

import json
from contextlib import closing
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from heartline.cli import app

ROOT = Path(__file__).parents[1] / "fixtures" / "claude-transcripts" / "projects"
START = 1_699_952_400  # 2023-11-14T09:00:00Z
runner = CliRunner(env={"COLUMNS": "200"})


def predict(db, *args, root=ROOT, subject="predicted"):
    return runner.invoke(
        app, ["transcripts", "predict", str(root), "--subject", subject, *args, "--db", str(db)]
    )


def query(db, sql, *params):
    with closing(duckdb.connect(str(db), read_only=True)) as con:
        return con.execute(sql, list(params)).fetchall()


def test_predicting_the_tree_stores_the_rewritten_heartbeats(tmp_path):
    db = tmp_path / "p.duckdb"
    result = predict(db)
    assert result.exit_code == 0, result.output
    assert (
        "3 transcripts, 24 lines, 2 malformed and 1 empty skipped, 8 heartbeats predicted"
        in result.output
    )
    assert (
        "After the rewrite: 5 heartbeats, 4 file and 1 app. "
        "Stored under predicted as claude-predicted: 5 inserted, 0 duplicate."
    ) in result.output
    assert query(db, "SELECT count(*) FROM heartbeats WHERE subject = 'predicted'") == [(5,)]


def test_each_transcript_is_listed_with_its_lines_and_heartbeats(tmp_path):
    result = predict(tmp_path / "p.duckdb")
    rows = [
        [cell.strip() for cell in line.strip("│ ").split("│")]
        for line in result.output.splitlines()
        if line.startswith("│")
    ]
    assert rows == [
        ["transcript", "lines", "malformed", "heartbeats"],
        [
            "-home-demo-app/0a1b2c3d-0000-4000-8000-000000000001/subagents/agent-a1b2c3.jsonl",
            "4",
            "0",
            "0",
        ],
        ["-home-demo-app/0a1b2c3d-0000-4000-8000-000000000001.jsonl", "15", "0", "7"],
        ["-home-demo-odd/00000000-0000-4000-8000-0000000000aa.jsonl", "5", "2", "1"],
    ]


def test_inspect_stats_shows_the_stored_rows(tmp_path):
    db = tmp_path / "p.duckdb"
    assert predict(db).exit_code == 0
    stats = runner.invoke(app, ["inspect", "stats", "--subject", "predicted", "--db", str(db)])
    assert stats.exit_code == 0, stats.output
    for expected in ("claude-predicted", "ai coding", "claude-code", "2023-11-14 09:00:00Z"):
        assert expected in stats.output
    head = runner.invoke(app, ["inspect", "head", "--subject", "predicted", "--db", str(db)])
    assert "/home/demo/app/test_health.py" in head.output


def test_the_rows_carry_what_the_prediction_found(tmp_path):
    db = tmp_path / "p.duckdb"
    predict(db)
    rows = query(
        db,
        "SELECT type, entity, is_write, ai_line_changes, ai_prompt_length, ai_input_tokens, "
        "ai_output_tokens, ai_model, editor, operating_system, source_format, category "
        "FROM heartbeats ORDER BY time",
    )
    model = "sonnet/4-5"
    assert rows[3] == (
        "file",
        "/home/demo/app/test_health.py",
        True,
        3,
        None,
        570,
        115,
        model,
        "claude-code",
        None,
        "claude-predicted",
        "ai coding",
    )
    assert rows[0][:5] == ("file", "/home/demo/app/app.py", False, None, 32)
    assert rows[4][:2] == ("app", "Claude 00000000-0000-4000-8000-0000000000aa")


def test_the_imports_row_says_what_was_assumed(tmp_path):
    db = tmp_path / "p.duckdb"
    predict(db, "--sync-time", str(START + 30), "--os", "linux", "--plugin", "claude-code/1 x/2")
    ((name, sha, meta),) = query(db, "SELECT file_name, file_sha256, meta FROM imports")
    assert (name, sha) == ("projects", None)
    assert json.loads(meta) == {
        "root": str(ROOT),
        "sync_times": [START + 30.0],
        "plugin": "claude-code/1 x/2",
        "os": "linux",
    }


def test_predicting_again_inserts_nothing_new(tmp_path):
    db = tmp_path / "p.duckdb"
    predict(db)
    again = predict(db)
    assert "5 inserted, 0 duplicate" not in again.output
    assert "0 inserted, 5 duplicate" in again.output
    assert query(db, "SELECT count(*) FROM heartbeats") == [(5,)]
    assert query(db, "SELECT count(*) FROM imports") == [(2,)]


def test_sync_times_decide_which_app_heartbeats_become_file_heartbeats(tmp_path):
    # Syncs at 30 s, 120 s and an hour on: the Bash, string and array results are alone in their
    # batch, so they stay app heartbeats (8 heartbeats, 4 of them app) where one batch gives 5.
    db = tmp_path / "p.duckdb"
    syncs = [f"--sync-time={START + offset}" for offset in (30, 120, 3700)]
    result = predict(db, *syncs, subject="batched")
    assert "After the rewrite: 8 heartbeats, 4 file and 4 app." in result.output
    assert query(db, "SELECT type, count(*) FROM heartbeats GROUP BY type ORDER BY type") == [
        ("app", 4),
        ("file", 4),
    ]


def test_a_sync_time_with_no_offset_is_read_in_the_zone(tmp_path):
    # 14:30:30 in Kolkata is 09:00:30 UTC, START + 30.
    db = tmp_path / "p.duckdb"
    predict(db, "--tz", "Asia/Kolkata", "--sync-time", "2023-11-14T14:30:30")
    ((meta,),) = query(db, "SELECT meta FROM imports")
    assert json.loads(meta)["sync_times"] == [START + 30.0]


def test_naming_the_machine_gives_the_operating_system_and_the_cli_header(tmp_path):
    db = tmp_path / "p.duckdb"
    predict(db, "--os", "windows", "--cli-version", "2.28.4")
    rows = query(db, "SELECT DISTINCT operating_system, editor FROM heartbeats")
    assert rows == [("windows", "claude-code")]
    ((agent,),) = query(db, "SELECT user_agent FROM heartbeats WHERE ai_prompt_length = 32")
    assert agent.startswith("wakatime/2.28.4 (windows-unknown-unknown) go1 claude-code/2.0.1 ")


def test_a_directory_with_no_transcript_is_an_error(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    result = predict(tmp_path / "p.duckdb", root=empty)
    assert result.exit_code == 1
    assert "error: no *.jsonl transcripts under" in result.output


@pytest.mark.parametrize(
    ("args", "exit_code", "message"),
    [
        (["--tz", "Mars/Olympus"], 1, "unknown time zone 'Mars/Olympus'"),
        (["--sync-time", "noon"], 2, "--sync-time"),
    ],
)
def test_a_wrong_option_is_refused(tmp_path, args, exit_code, message):
    result = predict(tmp_path / "p.duckdb", *args)
    assert result.exit_code == exit_code
    assert message in result.output


def test_a_root_that_does_not_exist_and_a_missing_subject_are_usage_errors(tmp_path):
    missing = runner.invoke(
        app,
        ["transcripts", "predict", str(tmp_path / "nope"), "--subject", "s", "--db", "x.duckdb"],
    )
    assert missing.exit_code == 2
    no_subject = runner.invoke(app, ["transcripts", "predict", str(ROOT), "--db", "x.duckdb"])
    assert no_subject.exit_code == 2
