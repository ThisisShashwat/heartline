"""`heartline runs validate` through the CLI, on tests/fixtures/runs/runs.jsonl (14 November 2023).

Windows: run 1 09:00 to 10:00 (session ...01), run 2 10:30 to 11:00 (session ...02), run 3 12:00
with no end event so it owns the time until 14:00 (no session id), run 4 14:00 to 14:10 (...04).
Tolerance 10 s. Every heartbeat is `ai coding` unless it says otherwise.

Observed:
  run 1: 09:00:30 /a.py, 09:01:00 /a.py and 09:30:00 /b.py with the run's session, 09:40:00 /c.py
         with another session, 09:50:00 /h.py a human heartbeat (category coding) with none.
  run 2: 10:40:00 /x.py and 10:40:50 /x.py, both with the run's session.
  run 3: 12:05:00 /y.py with no session.   run 4: none.
Predicted:
  run 1: 09:00:35 /a.py, 09:01:00 /a.py, 09:30:20 /b.py, 09:45:00 /d.py.
  run 2: 10:40:00 /x.py, 10:41:00 /x.py.   run 3: none.   run 4: 14:05:00 /z.py, 14:05:30 /z.py.

Pairs at 10 s:
  run 1: 09:00:35-09:00:30 (5 s) and 09:01:00-09:01:00 pair, 09:30:20 is 20 s from 09:30:00 and
         does not: 2 paired, of 4 predicted and 4 observed (the human heartbeat is not compared),
         so precision 0.500 and recall 0.500. Session: 3 the run's, 1 another, 1 none (5 in the
         window), unattributed 2 of 5 = 0.400, and the key does not hold.
  run 2: 10:40:00-10:40:00 and 10:41:00-10:40:50 (exactly 10 s, which counts): 2 paired of 2 and 2,
         precision 1.000 and recall 1.000. Session 2/0/0, unattributed 0.000, the key holds.
  run 3: nothing predicted, one observed: precision none, recall 0.000. No session id: no key.
  run 4: two predicted, none observed: precision 0.000, recall none. Nothing in the window: no
         evidence for the key, no share.

Hackatime credit (120 s cap, the first heartbeat of a window earns 0), all categories:
  run 1 observed: gaps 30, 1,740, 600 and 600 give 30 + 120 + 120 + 120 = 390 s.
  run 1 predicted: gaps 25, 1,760 and 880 give 25 + 120 + 120 = 265 s.
  run 2: observed 50 s, predicted 60 s.   run 3: 0 and 0 (one heartbeat, none).
  run 4: 0 and 30 s.
WakaTime (900 s), run 1 observed: it credits 30 + 600 + 600 = 1,230 s and drops the 1,740 s gap.
"""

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
SESSION_1 = "aaaaaaaa-0000-4000-8000-000000000001"
SESSION_2 = "aaaaaaaa-0000-4000-8000-000000000002"
runner = CliRunner(env={"COLUMNS": "300"})


def epoch(clock):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


def row(clock, entity, category="ai coding", session=None):
    return heartbeat(time=epoch(clock), entity=entity, category=category, ai_session=session)


def put(con, subject, rows):
    import_id = create_import(con, subject, "hackatime-export")
    insert_batch(con, import_id, subject, rows)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("validate") / "runs.duckdb"
    with closing(connect(path)) as con:
        migrate(con)
        put(
            con,
            "obs",
            [
                row("09:00:30", "/a.py", session=SESSION_1),
                row("09:01:00", "/a.py", session=SESSION_1),
                row("09:30:00", "/b.py", session=SESSION_1),
                row("09:40:00", "/c.py", session="another-session"),
                row("09:50:00", "/h.py", category="coding"),
                row("10:40:00", "/x.py", session=SESSION_2),
                row("10:40:50", "/x.py", session=SESSION_2),
                row("12:05:00", "/y.py"),
            ],
        )
        put(
            con,
            "pred",
            [
                row("09:00:35", "/a.py"),
                row("09:01:00", "/a.py"),
                row("09:30:20", "/b.py"),
                row("09:45:00", "/d.py"),
                row("10:40:00", "/x.py"),
                row("10:41:00", "/x.py"),
                row("14:05:00", "/z.py"),
                row("14:05:30", "/z.py"),
            ],
        )
    loaded = runner.invoke(app, ["runs", "load", str(FIXTURE), "--db", str(path)])
    assert loaded.exit_code == 0, loaded.output
    return path


def validate(db, *args):
    return runner.invoke(
        app,
        ["runs", "validate", "--observed", "obs", "--predicted", "pred", *args, "--db", str(db)],
    )


def rows_of(output):
    return [
        [cell.strip() for cell in line.strip("│ ").split("│")]
        for line in output.splitlines()
        if line.startswith("│")
    ]


def test_precision_recall_the_session_key_and_the_credit_of_each_side_per_run(db):
    result = validate(db, "--tolerance", "10")
    assert result.exit_code == 0, result.output
    assert rows_of(result.output) == [
        [
            *["run", "task", "start (UTC)", "predicted", "observed", "paired"],
            *["precision", "recall", "session same/other/none", "unattributed", "key holds"],
            *["observed hackatime s", "predicted hackatime s"],
        ],
        [
            *["20231114T085955Z", "001-first", "2023-11-14 09:00:00", "4", "4", "2"],
            *["0.500", "0.500", "3/1/1", "0.400", "no", "390.000", "265.000"],
        ],
        [
            *["20231114T103000Z", "002-second", "2023-11-14 10:30:00", "2", "2", "2"],
            *["1.000", "1.000", "2/0/0", "0.000", "yes", "50.000", "60.000"],
        ],
        [
            *["20231114T120000Z", "003-crashed", "2023-11-14 12:00:00", "0", "1", "0"],
            *["-", "0.000", "-", "-", "-", "0.000", "0.000"],
        ],
        [
            *["20231114T140000Z", "004-fourth", "2023-11-14 14:00:00", "2", "0", "0"],
            *["0.000", "-", "0/0/0", "-", "no evidence", "0.000", "30.000"],
        ],
    ]


def test_the_notes_say_what_a_pair_is_and_how_many_runs_the_session_key_holds_in(db):
    output = validate(db, "--tolerance", "10").output
    assert "Pairs: same type and entity, at most 10 s apart, each used once." in output
    assert (
        "Runs where ai_session equals the run's session id: holds 1, fails 1, no evidence 1, "
        "no session id 1."
    ) in output


def test_a_larger_tolerance_pairs_the_late_heartbeat(db):
    # At 30 s the 09:30:20 prediction pairs with 09:30:00: 3 of 4 on each side in run 1.
    first = rows_of(validate(db, "--tolerance", "30").output)[1]
    assert first[5:8] == ["3", "0.750", "0.750"]


def test_the_default_tolerance_is_a_minute(db):
    # At 60 s the 09:45:00 prediction still pairs with nothing (09:40:00 is another entity).
    result = validate(db)
    assert "at most 60 s apart" in result.output
    assert rows_of(result.output)[1][5:8] == ["3", "0.750", "0.750"]


def test_every_engine_asked_for_is_a_column_for_each_side(db):
    result = validate(db, "--tolerance", "10", "--engine", "hackatime", "--engine", "wakatime")
    rows = rows_of(result.output)
    assert rows[0][-4:] == [
        "observed hackatime s",
        "observed wakatime s",
        "predicted hackatime s",
        "predicted wakatime s",
    ]
    # Predicted, run 1: WakaTime credits 25 and 880 (both under 900 s) and drops the 1,760 s gap.
    assert rows[1][-4:] == ["390.000", "1230.000", "265.000", "905.000"]


def test_times_are_shown_in_the_zone(db):
    rows = rows_of(validate(db, "--tz", "Asia/Kolkata").output)
    assert rows[0][2] == "start (Asia/Kolkata)"
    assert rows[1][2] == "2023-11-14 14:30:00"


def test_json_has_the_pairs_the_key_and_the_seconds_lost_by_cause(db):
    data = unwrap(validate(db, "--tolerance", "10", "--json").output, "runs")
    first, second, crashed, fourth = data
    assert first["matching"] == {
        "predicted": 4,
        "observed": 4,
        "matched": 2,
        "precision": 0.5,
        "recall": 0.5,
    }
    assert first["session"] == {
        "session_id": SESSION_1,
        "window": 5,
        "same": 3,
        "other": 1,
        "none": 1,
        "unattributed_share": 0.4,
        "holds": False,
    }
    # Observed, run 1: three gaps over 120 s lose (1,740 - 120) + 2 x (600 - 120) = 2,580 s.
    assert first["observed"]["hackatime"]["credited_s"] == 390.0
    assert first["observed"]["hackatime"]["lost_s"]["capped"] == 2580.0
    assert first["predicted"]["hackatime"]["lost_s"]["capped"] == 2400.0
    assert (first["start"], first["window_end"], first["tolerance_s"]) == (
        epoch("09:00:00"),
        epoch("10:00:00"),
        10.0,
    )
    assert second["session"]["holds"] is True
    assert crashed["session"] is None
    assert crashed["window_end"] == epoch("14:00:00")  # the next run's start
    assert crashed["matching"]["precision"] is None
    assert fourth["session"]["holds"] is None
    assert fourth["matching"]["recall"] is None


def test_with_no_runs_saved_it_says_how_to_save_them(tmp_path):
    path = tmp_path / "r.duckdb"
    with closing(connect(path)) as con:
        migrate(con)
        put(con, "obs", [row("09:00:30", "/a.py")])
        put(con, "pred", [row("09:00:30", "/a.py")])
    result = validate(path)
    assert result.exit_code == 0
    assert "no runs saved: `heartline runs load runs.jsonl` first." in result.output


def test_both_subjects_are_required(db):
    result = runner.invoke(app, ["runs", "validate", "--observed", "obs", "--db", str(db)])
    assert result.exit_code == 2
    assert "--predicted" in result.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--tolerance", "0"], "the tolerance must be a positive number of seconds"),
        (["--tolerance", "-5"], "the tolerance must be a positive number of seconds"),
        (["--engine", "nope"], "unknown engine 'nope'"),
        (["--tz", "Mars/Olympus"], "unknown time zone 'Mars/Olympus'"),
    ],
)
def test_a_wrong_choice_is_a_plain_error_with_status_one(db, args, message):
    result = validate(db, *args)
    assert result.exit_code == 1
    assert f"error: {message}" in result.output


@pytest.mark.parametrize("flag", ["--observed", "--predicted"])
def test_a_subject_with_no_heartbeats_is_a_plain_error(db, flag):
    other = "--predicted" if flag == "--observed" else "--observed"
    result = runner.invoke(
        app,
        ["runs", "validate", flag, "you", other, "obs", "--db", str(db)],
    )
    assert result.exit_code == 1
    assert "error: no heartbeats for subject 'you'" in result.output
