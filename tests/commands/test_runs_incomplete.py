"""A run killed before its end event was written, through the CLI (T095).

tests/fixtures/runs/runs.jsonl on 14 November 2023 (UTC): run `003-crashed` starts at 12:00 with no
end event and run 4 starts at 14:00, so without help it owns [12:00, 14:00). The transcript
`crashed-session.jsonl` starts at 12:00:20 and its last line is at 12:41:00, so with it the run
owns [12:00, 12:41:00] and nothing after.

Observed heartbeats, all `ai coding` on /y.py: 12:05:00 and 12:40:00 with the session
`crashed-session`, and 13:30:00 with none (somebody else's, after the run died).
  Window to 14:00: 12:05:00, 12:40:00, 13:30:00 -> 0 + 120 (gap 2,100 capped) + 120 (gap 3,000
  capped) = 240 s, session 2 the run's, 0 other, 1 none.
  Window to 12:41:00: 12:05:00, 12:40:00 -> 0 + 120 = 120 s, session 2/0/0, and the key holds.
"""

import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from jsondoc import unwrap

FIXTURE = Path(__file__).parents[1] / "fixtures" / "runs" / "runs.jsonl"
CRASHED = "20231114T120000Z"
SESSION = "crashed-session"
runner = CliRunner(env={"COLUMNS": "300"})


def epoch(clock):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


def row(clock, session=None):
    return heartbeat(time=epoch(clock), entity="/y.py", category="ai coding", ai_session=session)


def put(con, subject, rows):
    insert_batch(con, create_import(con, subject, "hackatime-export"), subject, rows)


def stamp(clock):
    return datetime.fromtimestamp(epoch(clock), UTC).isoformat().replace("+00:00", "Z")


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("incomplete") / "runs.duckdb"
    with closing(connect(path)) as con:
        migrate(con)
        put(con, "obs", [row("12:05:00", SESSION), row("12:40:00", SESSION), row("13:30:00")])
        put(con, "pred", [row("12:05:00")])
    return path


@pytest.fixture(scope="module")
def transcripts(tmp_path_factory):
    folder = tmp_path_factory.mktemp("transcripts")
    times = ["12:00:20", "12:20:00", "12:41:00"]
    lines = [json.dumps({"type": "user", "timestamp": stamp(clock)}) for clock in times]
    (folder / f"{SESSION}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return folder


def run(*args):
    return runner.invoke(app, [*map(str, args)])


def load(db, *options):
    return run("runs", "load", FIXTURE, *options, "--db", db)


def cells(output, run_id):
    for line in output.splitlines():
        if line.startswith("│") and run_id in line:
            return [cell.strip() for cell in line.strip("│ ").split("│")]
    raise AssertionError(f"no row for {run_id} in {output}")


def test_without_transcripts_the_load_says_the_run_is_incomplete_and_what_it_owns(db):
    result = load(db)
    assert result.exit_code == 0, result.output
    assert "4 runs saved from runs.jsonl, 1 with no end event, 6 lines skipped." in result.output
    assert (
        f"incomplete run {CRASHED}: no end event; no --transcripts folder was given; "
        "it owns the time until the next run starts, or all time after it if it is the last."
    ) in " ".join(result.output.split())


def test_without_transcripts_the_window_runs_to_the_next_start(db):
    load(db)
    result = run("runs", "--observed", "obs", "--db", db)
    assert cells(result.output, CRASHED)[3:] == [
        "2023-11-14 12:00:00",
        "-",
        "incomplete",
        "3",
        "240.000",
    ]
    text = " ".join(result.output.split())
    assert f"Run {CRASHED} is incomplete: no end event" in text
    assert "no transcript gave its end, so it owns the time until the next run starts" in text


def test_a_transcript_gives_the_end_and_the_window_stops_there(db, transcripts):
    result = load(db, "--transcripts", transcripts)
    assert result.exit_code == 0, result.output
    assert (
        f"incomplete run {CRASHED}: no end event; its end is the last line of "
        f"{SESSION}.jsonl, 2023-11-14 12:41:00 UTC."
    ) in " ".join(result.output.split())
    listed = run("runs", "--observed", "obs", "--db", db)
    assert cells(listed.output, CRASHED)[3:] == [
        "2023-11-14 12:00:00",
        "2023-11-14 12:41:00",
        "incomplete",
        "2",
        "120.000",
    ]
    text = " ".join(listed.output.split())
    assert (
        f"Run {CRASHED} is incomplete: no end event, so it was killed or crashed, or it is the "
        "last run and still going; its end, 2023-11-14 12:41:00 UTC, is the last line of its "
        f"transcript, session {SESSION}."
    ) in text


def test_the_json_names_the_source_of_each_end(db, transcripts):
    load(db, "--transcripts", transcripts)
    data = unwrap(run("runs", "--observed", "obs", "--json", "--db", db).output, "runs")
    by_id = {r["run_id"]: r for r in data}
    crashed = by_id[CRASHED]
    assert (crashed["status"], crashed["end"], crashed["session_id"]) == (
        "incomplete",
        epoch("12:41:00"),
        SESSION,
    )
    assert crashed["end_source"] == "transcript"
    assert epoch("12:41:00") < crashed["window_end"] < epoch("12:41:00") + 1e-6
    assert crashed["exit_code"] is None
    assert [r["end_source"] for r in data] == ["event", "event", "transcript", "event"]
    assert by_id["20231114T140000Z"]["window_end"] == epoch("14:10:00")  # the next run is as before


def test_a_transcript_that_matches_nothing_is_said_so_and_the_run_keeps_the_old_window(
    db, tmp_path
):
    other = tmp_path / "other"
    other.mkdir()
    (other / "elsewhere.jsonl").write_text(
        json.dumps({"type": "user", "timestamp": stamp("11:00:00")}) + "\n", encoding="utf-8"
    )
    result = load(db, "--transcripts", other)
    assert result.exit_code == 0, result.output
    text = " ".join(result.output.split())
    assert f"incomplete run {CRASHED}: no end event; no transcript under " in text
    assert "starts within 300 s of it; it owns the time until the next run starts" in text
    listed = run("runs", "--observed", "obs", "--json", "--db", db)
    crashed = next(r for r in unwrap(listed.output, "runs") if r["run_id"] == CRASHED)
    assert (crashed["end"], crashed["end_source"], crashed["window_end"]) == (
        None,
        None,
        epoch("14:00:00"),
    )


def test_loading_again_without_transcripts_takes_the_end_back(db, transcripts):
    load(db, "--transcripts", transcripts)
    load(db)
    data = unwrap(run("runs", "--json", "--db", db).output, "runs")
    crashed = next(r for r in data if r["run_id"] == CRASHED)
    assert (crashed["end"], crashed["end_source"], crashed["session_id"]) == (None, None, None)


def test_a_complete_run_is_untouched_by_a_transcript_that_starts_with_it(db, tmp_path):
    folder = tmp_path / "t"
    folder.mkdir()
    lines = [json.dumps({"type": "user", "timestamp": stamp(c)}) for c in ("09:00:10", "09:58:00")]
    (folder / "first.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    load(db, "--transcripts", folder)
    data = unwrap(run("runs", "--json", "--db", db).output, "runs")
    first = data[0]
    assert (first["end"], first["end_source"], first["status"]) == (
        epoch("10:00:00"),
        "event",
        "ok",
    )


@pytest.mark.parametrize("what", ["missing", "a file"])
def test_a_transcripts_path_that_is_not_a_folder_is_a_usage_error_and_nothing_is_saved(
    tmp_path, what
):
    path = tmp_path / "nothing"
    if what == "a file":
        path.write_text("not a folder", encoding="utf-8")
    database = tmp_path / "r.duckdb"
    result = load(database, "--transcripts", path)
    assert result.exit_code == 2
    assert not database.exists()


def test_validate_checks_the_session_key_of_a_run_that_got_its_session_from_the_transcript(
    db, transcripts
):
    load(db, "--transcripts", transcripts)
    result = run("runs", "validate", "--observed", "obs", "--predicted", "pred", "--db", db)
    assert result.exit_code == 0, result.output
    crashed = cells(result.output, CRASHED)
    assert crashed[3:] == [
        *["1", "2", "1", "1.000", "0.500"],  # predicted, observed, paired, precision, recall
        *["2/0/0", "0.000", "yes", "120.000", "0.000"],
    ]
    text = " ".join(result.output.split())
    assert f"Run {CRASHED} is incomplete" in text
    assert "is the last line of its transcript" in text


def test_validate_without_the_transcript_has_no_key_and_says_what_the_run_owns(db):
    load(db)
    result = run("runs", "validate", "--observed", "obs", "--predicted", "pred", "--db", db)
    crashed = cells(result.output, CRASHED)
    assert crashed[8:11] == ["-", "-", "-"]
    assert "no transcript gave its end, so it owns the time until the next run starts" in " ".join(
        result.output.split()
    )


def test_validate_json_has_the_source_of_the_end(db, transcripts):
    load(db, "--transcripts", transcripts)
    result = run(
        *["runs", "validate", "--observed", "obs", "--predicted", "pred", "--json", "--db", db]
    )
    runs = {r["run_id"]: r for r in unwrap(result.output, "runs")}
    assert runs[CRASHED]["end_source"] == "transcript"
    assert runs[CRASHED]["session"]["session_id"] == SESSION
    assert runs["20231114T085955Z"]["end_source"] == "event"
