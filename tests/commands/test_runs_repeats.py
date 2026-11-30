"""A run with a second end event, through the reader and the CLI (run 032).

`scripts/agent.sh` once wrote a second end line for run 20261130T050715Z from a broken script tail:
exit 127, an empty session, one second after the real end (exit 0, a session id). `runs.jsonl`
is never edited, so the readers keep the first end event of a run and warn about the rest.

The synthetic file below has the same shape: run `a` ends at 09:00:10 (exit 0, session `s-real`)
and again at 09:00:11 (exit 127, no session), and run `b` has two starts. Lines: 1 start a, 2 end a,
3 the second end of a, 4 start b, 5 the second start of b (a different task), 6 end b.
"""

import json
from contextlib import closing
from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from heartline.transcripts.runs import Repeat, read_runs
from jsondoc import unwrap

runner = CliRunner(env={"COLUMNS": "300"})


def with_subjects(db):
    """`runs validate` refuses a subject with no heartbeats: give both one, at 09:00:05."""
    with closing(connect(db)) as con:
        migrate(con)
        for subject in ("o", "p"):
            row = heartbeat(time=stamp_epoch(5), entity="/a.py", category="ai coding")
            insert_batch(con, create_import(con, subject, "hackatime-export"), subject, [row])


def stamp_epoch(second):
    return datetime(2023, 11, 14, 9, 0, second, tzinfo=UTC).timestamp()


def stamp(second, minute=0):
    return datetime(2023, 11, 14, 9, minute, second, tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def start(run_id, task, minute=0):
    return {"event": "start", "run_id": run_id, "at": stamp(0, minute), "task": task, "mode": "x"}


def end(run_id, second, exit_code, session, minute=0):
    return {
        "event": "end",
        "run_id": run_id,
        "at": stamp(second, minute),
        "session_id": session,
        "exit_code": exit_code,
        "is_error": exit_code != 0,
    }


LINES = [
    start("a", "first"),
    end("a", 10, 0, "s-real"),
    end("a", 11, 127, ""),
    start("b", "second", minute=10),
    start("b", "the later start", minute=11),
    end("b", 30, 0, "s-b", minute=12),
]


@pytest.fixture
def runs_file(tmp_path):
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in LINES) + "\n", encoding="utf-8")
    return path


def test_the_first_end_event_of_a_run_is_the_one_kept(runs_file):
    found = read_runs(runs_file)
    first = found.runs[0]
    assert (first.run_id, first.exit_code, first.is_error, first.session_id) == (
        "a",
        0,
        False,
        "s-real",
    )
    assert first.ended_at == datetime(2023, 11, 14, 9, 0, 10, tzinfo=UTC).timestamp()
    assert (first.status, first.end_source) == ("ok", "event")


def test_the_later_events_are_listed_with_their_run_kind_and_line(runs_file):
    found = read_runs(runs_file)
    assert found.repeats == [Repeat("a", "end", 3), Repeat("b", "start", 5)]
    assert found.skipped == 2
    assert [(run.run_id, run.repeats) for run in found.runs] == [("a", 1), ("b", 1)]


def test_the_first_start_of_a_run_is_the_one_kept(runs_file):
    second = read_runs(runs_file).runs[1]
    assert (second.task, second.exit_code, second.session_id) == ("second", 0, "s-b")


def test_a_file_without_repeats_lists_none(tmp_path):
    path = tmp_path / "runs.jsonl"
    path.write_text(json.dumps(LINES[0]) + "\n" + json.dumps(LINES[1]) + "\n", encoding="utf-8")
    found = read_runs(path)
    assert (found.repeats, found.skipped, found.runs[0].repeats) == ([], 0, 0)


def test_the_order_of_the_ends_decides_not_their_exit_code(tmp_path):
    """A failing end first is kept too: the rule is the first, not the best."""
    path = tmp_path / "runs.jsonl"
    lines = [LINES[0], end("a", 10, 127, ""), end("a", 11, 0, "s-real")]
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    kept = read_runs(path).runs[0]
    assert (kept.exit_code, kept.status) == (127, "error")


def test_load_keeps_the_first_end_and_warns_naming_the_run_and_the_line(runs_file, tmp_path):
    db = tmp_path / "runs.duckdb"
    result = runner.invoke(app, ["runs", "load", str(runs_file), "--db", str(db)])
    assert result.exit_code == 0, result.output
    assert "2 runs saved from runs.jsonl, 0 with no end event, 2 lines skipped." in result.output
    assert "warning: run a has a later end event (line 3), ignored" in result.output
    assert "warning: run b has a later start event (line 5), ignored" in result.output
    assert "a run keeps its first start event and its first end event" in result.output
    listing = runner.invoke(app, ["runs", "--json", "--db", str(db)])
    runs = {row["run_id"]: row for row in unwrap(listing.output, "runs")}
    assert (runs["a"]["exit_code"], runs["a"]["session_id"], runs["a"]["status"]) == (
        0,
        "s-real",
        "ok",
    )


def test_load_of_a_file_with_no_repeats_prints_no_warning(tmp_path):
    path = tmp_path / "runs.jsonl"
    path.write_text(json.dumps(LINES[0]) + "\n" + json.dumps(LINES[1]) + "\n", encoding="utf-8")
    result = runner.invoke(app, ["runs", "load", str(path), "--db", str(tmp_path / "x.duckdb")])
    assert result.exit_code == 0, result.output
    assert "warning" not in result.output


def test_validate_warns_about_the_repeats_it_was_loaded_with(runs_file, tmp_path):
    db = tmp_path / "runs.duckdb"
    with_subjects(db)
    runner.invoke(app, ["runs", "load", str(runs_file), "--db", str(db)])
    result = runner.invoke(
        app, ["runs", "validate", "--observed", "o", "--predicted", "p", "--db", str(db)]
    )
    assert result.exit_code == 0, result.output
    assert (
        "warning: run a had 1 later start or end event ignored when it was loaded" in result.output
    )
    assert (
        "warning: run b had 1 later start or end event ignored when it was loaded" in result.output
    )


def test_loading_again_keeps_the_count_and_does_not_add_to_it(runs_file, tmp_path):
    db = tmp_path / "runs.duckdb"
    with_subjects(db)
    for _ in range(2):
        runner.invoke(app, ["runs", "load", str(runs_file), "--db", str(db)])
    result = runner.invoke(
        app, ["runs", "validate", "--observed", "o", "--predicted", "p", "--db", str(db)]
    )
    assert result.output.count("had 1 later start or end event ignored") == 2


def test_validate_of_runs_with_no_repeats_prints_no_warning(tmp_path):
    path = tmp_path / "runs.jsonl"
    path.write_text(json.dumps(LINES[0]) + "\n" + json.dumps(LINES[1]) + "\n", encoding="utf-8")
    db = tmp_path / "x.duckdb"
    with_subjects(db)
    runner.invoke(app, ["runs", "load", str(path), "--db", str(db)])
    result = runner.invoke(
        app, ["runs", "validate", "--observed", "o", "--predicted", "p", "--db", str(db)]
    )
    assert result.exit_code == 0, result.output
    assert "warning" not in result.output
