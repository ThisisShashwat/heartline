"""The runs.jsonl reader, the `runs` table and the windows a run owns.

The fixture is tests/fixtures/runs/runs.jsonl (its README lists every line): four runs and six
lines that give nothing. All times are 14 November 2023 UTC.
"""

import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.transcripts.runs import NEVER, Run, load_runs, read_runs, save_runs, windows

FIXTURE = Path(__file__).parents[1] / "fixtures" / "runs" / "runs.jsonl"
REAL = Path(__file__).parents[2] / "docs" / "runs.jsonl"


def at(hour, minute=0):
    return datetime(2023, 11, 14, hour, minute, tzinfo=UTC).timestamp()


def test_the_fixture_has_four_runs_in_the_order_of_their_starts_and_six_skipped_lines():
    found = read_runs(FIXTURE)
    assert [run.run_id for run in found.runs] == [
        "20231114T085955Z",
        "20231114T103000Z",
        "20231114T120000Z",
        "20231114T140000Z",
    ]
    assert found.skipped == 6


def test_a_run_with_its_end_event():
    first = read_runs(FIXTURE).runs[0]
    assert first == Run(
        run_id="20231114T085955Z",
        started_at=at(9),
        ended_at=at(10),
        task="001-first",
        model="sonnet",
        mode="autonomous",
        claude="2.0.1 (Claude Code)",
        wakatime_cli="v2.28.4",
        session_id="aaaaaaaa-0000-4000-8000-000000000001",
        exit_code=0,
        is_error=False,
        end_source="event",
        repeats=1,  # fixture line 12, a second start
    )
    assert (first.open, first.status) == (False, "ok")


def test_a_run_that_ended_in_error():
    second = read_runs(FIXTURE).runs[1]
    assert (second.exit_code, second.is_error, second.status) == (1, True, "error")
    assert (second.started_at, second.ended_at) == (at(10, 30), at(11))


def test_a_run_with_no_end_event_is_open_and_has_none_of_the_end_fields():
    crashed = read_runs(FIXTURE).runs[2]
    assert (crashed.task, crashed.started_at) == ("003-crashed", at(12))
    assert (crashed.ended_at, crashed.session_id, crashed.exit_code, crashed.is_error) == (
        None,
        None,
        None,
        None,
    )
    assert (crashed.open, crashed.status, crashed.end_source) == (True, "incomplete", None)


def test_a_run_whose_end_came_from_its_transcript_is_still_incomplete():
    crashed = read_runs(FIXTURE).runs[2]
    found = Run(**{**crashed.__dict__, "ended_at": at(12, 40), "end_source": "transcript"})
    assert (found.open, found.status, found.exit_code) == (True, "incomplete", None)


def test_the_label_is_the_mode():
    assert [run.mode for run in read_runs(FIXTURE).runs] == [
        "autonomous",
        "autonomous",
        "autonomous",
        "prompted",
    ]


def test_the_first_start_of_a_run_stays_when_the_file_repeats_it():
    first = read_runs(FIXTURE).runs[0]
    assert (first.task, first.started_at) == ("001-first", at(9))  # not 09:30, not `a repeat`


def test_the_reader_never_writes_the_file(tmp_path):
    copy = tmp_path / "runs.jsonl"
    shutil.copyfile(FIXTURE, copy)
    before = (copy.read_bytes(), copy.stat().st_mtime_ns)
    read_runs(copy)
    assert (copy.read_bytes(), copy.stat().st_mtime_ns) == before


def test_the_real_runs_file_has_the_keys_the_reader_expects():
    # Every line of the repository's own ground truth is used, bar the later duplicates of an event
    # (the log is append-only and has one: see the next test).
    found = read_runs(REAL)
    assert found.runs
    assert found.skipped == len(found.repeats)
    assert all(run.mode == "autonomous" and run.task for run in found.runs)


def test_run_20261130T050715Z_keeps_its_real_end_and_not_the_bogus_second_one():
    """agent.sh wrote an end line with exit 127 and no session one second after the real one (exit
    0, session e15facbe-...): the file is never edited, so the reader has to keep the first."""
    run = {run.run_id: run for run in read_runs(REAL).runs}["20261130T050715Z"]
    assert (run.exit_code, run.is_error, run.status, run.repeats) == (0, False, "ok", 1)
    assert (run.session_id or "").startswith("e15facbe-")


def test_a_start_line_with_no_end_line_in_the_real_file_is_kept_as_an_incomplete_run():
    """Run 20261118T184825Z (run 019) was killed by an app restart: it has a start line and no end
    line, and it must be in the table with no end, not dropped and not made up."""
    lines = REAL.read_text(encoding="utf-8").splitlines()
    starts = [line for line in lines if '"event":"start"' in line]
    found = read_runs(REAL)
    assert len(found.runs) == len(starts)  # no start line is dropped
    killed = {run.run_id: run for run in found.runs}["20261118T184825Z"]
    assert (killed.ended_at, killed.end_source, killed.session_id) == (None, None, None)
    assert (killed.open, killed.status) == (True, "incomplete")
    assert all(run.status == "incomplete" for run in found.runs if run.ended_at is None)


@pytest.mark.parametrize(
    ("lines", "runs", "skipped"),
    [
        ([], 0, 0),
        (["", "  ", "\t"], 0, 0),
        (['{"event":"start","run_id":"a","at":"2023-11-14T09:00:00Z"}'], 1, 0),
        (['{"event":"start","run_id":"a","at":"2023-11-14T09:00:00+00:00"}'], 1, 0),
        (['{"event":"start","run_id":"","at":"2023-11-14T09:00:00Z"}'], 0, 1),
        (['{"event":"start","run_id":5,"at":"2023-11-14T09:00:00Z"}'], 0, 1),
        (['{"event":"start","run_id":"a"}'], 0, 1),
        (['{"event":"start","run_id":"a","at":12345}'], 0, 1),
        (['{"event":"stop","run_id":"a","at":"2023-11-14T09:00:00Z"}'], 0, 1),
        (["[1, 2]", '"text"', "null", "7"], 0, 4),
        (['{"event":"end","run_id":"a","at":"2023-11-14T09:00:00Z"}'], 0, 1),
    ],
)
def test_what_a_line_gives(tmp_path, lines, runs, skipped):
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(lines), encoding="utf-8")
    found = read_runs(path)
    assert (len(found.runs), found.skipped) == (runs, skipped)


def test_an_end_before_its_start_in_the_file_still_pairs_with_it(tmp_path):
    path = tmp_path / "runs.jsonl"
    path.write_text(
        '{"event":"end","run_id":"a","at":"2023-11-14T10:00:00Z","exit_code":0,"is_error":false}\n'
        '{"event":"start","run_id":"a","at":"2023-11-14T09:00:00Z","mode":"m"}\n',
        encoding="utf-8",
    )
    (run,) = read_runs(path).runs
    assert (run.started_at, run.ended_at, run.status) == (at(9), at(10), "ok")


@pytest.mark.parametrize(
    ("end", "status"),
    [
        ('"exit_code":0,"is_error":false', "ok"),
        ('"exit_code":2,"is_error":false', "error"),
        ('"exit_code":0,"is_error":true', "error"),
        ('"exit_code":"0","is_error":"no"', "?"),  # wrong types are read as unknown
        ('"session_id":"s"', "?"),
    ],
)
def test_the_status_of_a_run_that_ended(tmp_path, end, status):
    path = tmp_path / "runs.jsonl"
    path.write_text(
        '{"event":"start","run_id":"a","at":"2023-11-14T09:00:00Z"}\n'
        '{"event":"end","run_id":"a","at":"2023-11-14T10:00:00Z",' + end + "}\n",
        encoding="utf-8",
    )
    assert read_runs(path).runs[0].status == status


def test_a_run_owns_the_time_from_its_start_to_its_end_and_a_crashed_one_until_the_next_start():
    spans = [(run.run_id, start, end) for run, start, end in windows(read_runs(FIXTURE).runs)]
    assert spans == [
        ("20231114T085955Z", at(9), at(10)),
        ("20231114T103000Z", at(10, 30), at(11)),
        ("20231114T120000Z", at(12), at(14)),  # the crashed run ends where the next begins
        ("20231114T140000Z", at(14), at(14, 10)),
    ]


def test_no_runs_own_no_windows():
    assert windows([]) == []


def test_the_last_run_with_no_end_owns_everything_after_it():
    runs = read_runs(FIXTURE).runs[:3]
    assert windows(runs)[-1][1:] == (at(12), NEVER)


def test_windows_come_out_in_time_order_whatever_order_they_go_in():
    runs = read_runs(FIXTURE).runs
    assert [r.run_id for r, *_ in windows(list(reversed(runs)))] == [r.run_id for r in runs]


def test_saved_runs_come_back_in_start_order(con):
    runs = read_runs(FIXTURE).runs
    save_runs(con, list(reversed(runs)))
    assert load_runs(con) == runs


def test_saving_a_run_again_replaces_it_so_an_open_run_gets_its_end(con):
    runs = read_runs(FIXTURE).runs
    save_runs(con, runs)
    closed = Run(
        **{
            **runs[2].__dict__,
            "ended_at": at(13),
            "exit_code": 0,
            "is_error": False,
            "end_source": "event",
        }
    )
    save_runs(con, [closed])
    saved = load_runs(con)
    assert len(saved) == 4
    assert (saved[2].ended_at, saved[2].status) == (at(13), "ok")


def test_the_end_source_survives_the_table(con):
    runs = read_runs(FIXTURE).runs
    found = Run(**{**runs[2].__dict__, "ended_at": at(12, 40), "end_source": "transcript"})
    save_runs(con, [*runs[:2], found, runs[3]])
    assert [(r.ended_at is not None, r.end_source) for r in load_runs(con)] == [
        (True, "event"),
        (True, "event"),
        (True, "transcript"),
        (True, "event"),
    ]


def test_the_migration_gives_a_run_saved_before_it_the_source_event(monkeypatch):
    """A database migrated to 0003 holds runs with no `end_source`: those with an end have an
    event, and an open run stays unknown."""
    import duckdb

    from heartline.store import migrate as migrations

    old = duckdb.connect()
    everything = migrations.load_migrations
    monkeypatch.setattr(migrations, "load_migrations", lambda: everything()[:3])
    migrations.migrate(old)
    old.execute(
        "INSERT INTO runs VALUES ('a', 1, 2, 't', 'm', 'autonomous', 'c', 'w', 's', 0, false)"
    )
    old.execute(
        "INSERT INTO runs VALUES ('b', 3, NULL, 't', 'm', 'autonomous', 'c', 'w', NULL, NULL, NULL)"
    )
    monkeypatch.undo()
    assert migrations.migrate(old) == [m.version for m in everything()[3:]]
    assert old.execute("SELECT run_id, end_source FROM runs ORDER BY run_id").fetchall() == [
        ("a", "event"),
        ("b", None),
    ]
    # Runs saved before 0005 have no repeats recorded, which reads as none.
    assert old.execute("SELECT run_id, repeats FROM runs ORDER BY run_id").fetchall() == [
        ("a", 0),
        ("b", 0),
    ]


@given(st.lists(st.text(max_size=80), max_size=12))
def test_no_file_content_makes_the_reader_raise(lines):
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "runs.jsonl"
        path.write_text("\n".join(lines), encoding="utf-8", errors="replace")
        found = read_runs(path)
    assert len({run.run_id for run in found.runs}) == len(found.runs)


def test_an_empty_session_id_is_no_session_id(tmp_path):
    """A run killed by SIGTERM (run 030) has `"session_id":""` and `exit_code` 143 in its end line:
    there is no session to compare `ai_session` with, so it is none, not the empty text."""
    path = tmp_path / "runs.jsonl"
    path.write_text(
        '{"event":"start","run_id":"a","at":"2023-11-14T09:00:00Z"}\n'
        '{"event":"end","run_id":"a","at":"2023-11-14T10:00:00Z","session_id":"","exit_code":143,'
        '"is_error":null}\n',
        encoding="utf-8",
    )
    (run,) = read_runs(path).runs
    assert (run.session_id, run.exit_code, run.status) == (None, 143, "error")
