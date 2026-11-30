"""`heartline runs` through the CLI, on tests/fixtures/runs/runs.jsonl and two subjects.

Windows (UTC, 14 November 2023): run 1 09:00 to 10:00, run 2 10:30 to 11:00 (error), run 3 12:00
with no end event so it owns the time until run 4 starts, run 4 14:00 to 14:10 (prompted).

Observed heartbeats, credited by Hackatime (120 s cap, the first heartbeat of a window earns 0):
  run 1: 09:00:30, 09:01:00, 09:30:00 -> 0 + 30 + 120 = 150 s (the last gap is 1,740 s).
  run 2: 10:40:00, 10:40:50 -> 0 + 50 = 50 s.
  11:30:00 is in no window.
  run 3: 12:05:00, 12:05:20, 13:00:00 -> 0 + 20 + 120 = 140 s (the last gap is 3,280 s).
  run 4: none.
Predicted heartbeats:
  run 1: 09:00:45, 09:02:00 -> 0 + 75 = 75 s.   run 2: none.
  run 3: 12:05:00 -> 0 s.   run 4: 14:05:00, 14:05:30 -> 0 + 30 = 30 s.
"""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import duckdb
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
runner = CliRunner(env={"COLUMNS": "250"})

OBSERVED = [
    *["09:00:30", "09:01:00", "09:30:00"],  # run 1
    *["10:40:00", "10:40:50"],  # run 2
    "11:30:00",  # in no window
    *["12:05:00", "12:05:20", "13:00:00"],  # run 3
]
PREDICTED = ["09:00:45", "09:02:00", "12:05:00", "14:05:00", "14:05:30"]


def epoch(clock):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


def put(con, subject, clocks):
    import_id = create_import(con, subject, "hackatime-export")
    rows = [heartbeat(time=epoch(c), entity=f"/f{n}.py") for n, c in enumerate(clocks)]
    insert_batch(con, import_id, subject, rows)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("runs") / "runs.duckdb"
    with closing(connect(path)) as con:
        migrate(con)
        put(con, "obs", OBSERVED)
        put(con, "pred", PREDICTED)
    loaded = runner.invoke(app, ["runs", "load", str(FIXTURE), "--db", str(path)])
    assert loaded.exit_code == 0, loaded.output
    return path


def runs(db, *args):
    return runner.invoke(app, ["runs", *args, "--db", str(db)])


def rows_of(output):
    return [
        [cell.strip() for cell in line.strip("│ ").split("│")]
        for line in output.splitlines()
        if line.startswith("│")
    ]


def test_load_says_what_it_saved_and_skipped(tmp_path):
    path = tmp_path / "r.duckdb"
    result = runner.invoke(app, ["runs", "load", str(FIXTURE), "--db", str(path)])
    assert result.exit_code == 0, result.output
    assert "4 runs saved from runs.jsonl, 1 with no end event, 6 lines skipped." in result.output
    with closing(duckdb.connect(str(path), read_only=True)) as con:
        assert con.execute("SELECT count(*) FROM runs").fetchall() == [(4,)]


def test_loading_the_file_again_changes_nothing_and_a_longer_file_closes_an_open_run(tmp_path):
    path = tmp_path / "r.duckdb"
    runner.invoke(app, ["runs", "load", str(FIXTURE), "--db", str(path)])
    runner.invoke(app, ["runs", "load", str(FIXTURE), "--db", str(path)])
    longer = tmp_path / "longer.jsonl"
    end = (
        '{"event":"end","run_id":"20231114T120000Z","at":"2023-11-14T13:30:00Z",'
        '"session_id":"s","exit_code":0,"is_error":false}\n'
    )
    longer.write_text(FIXTURE.read_text(encoding="utf-8") + end, encoding="utf-8")
    result = runner.invoke(app, ["runs", "load", str(longer), "--db", str(path)])
    assert "4 runs saved from longer.jsonl, 0 with no end event, 6 lines skipped." in result.output
    listed = runs(path)
    assert [row[5] for row in rows_of(listed.output)[1:]] == ["ok", "error", "ok", "ok"]


def test_the_loader_does_not_touch_the_file(tmp_path):
    copy = tmp_path / "runs.jsonl"
    copy.write_bytes(FIXTURE.read_bytes())
    before = (copy.read_bytes(), copy.stat().st_mtime_ns)
    runner.invoke(app, ["runs", "load", str(copy), "--db", str(tmp_path / "r.duckdb")])
    assert (copy.read_bytes(), copy.stat().st_mtime_ns) == before


def test_runs_with_their_label_window_and_credit_in_each_window(db):
    result = runs(db, "--observed", "obs", "--predicted", "pred")
    assert result.exit_code == 0, result.output
    assert rows_of(result.output) == [
        [
            "run",
            "task",
            "label",
            "start (UTC)",
            "end (UTC)",
            "status",
            "observed n",
            "observed hackatime s",
            "predicted n",
            "predicted hackatime s",
        ],
        [
            "20231114T085955Z",
            "001-first",
            "autonomous",
            "2023-11-14 09:00:00",
            "2023-11-14 10:00:00",
            "ok",
            "3",
            "150.000",
            "2",
            "75.000",
        ],
        [
            "20231114T103000Z",
            "002-second",
            "autonomous",
            "2023-11-14 10:30:00",
            "2023-11-14 11:00:00",
            "error",
            "2",
            "50.000",
            "0",
            "0.000",
        ],
        [
            "20231114T120000Z",
            "003-crashed",
            "autonomous",
            "2023-11-14 12:00:00",
            "-",
            "incomplete",
            "3",
            "140.000",
            "1",
            "0.000",
        ],
        [
            "20231114T140000Z",
            "004-fourth",
            "prompted",
            "2023-11-14 14:00:00",
            "2023-11-14 14:10:00",
            "ok",
            "0",
            "0.000",
            "2",
            "30.000",
        ],
    ]
    text = " ".join(result.output.split())
    assert "Run 20231114T120000Z is incomplete: no end event" in text
    assert "no transcript gave its end, so it owns the time until the next run starts" in text


def test_one_subject_alone_and_none(db):
    only = rows_of(runs(db, "--observed", "obs").output)
    assert only[0][6:] == ["observed n", "observed hackatime s"]
    assert [row[6:] for row in only[1:]] == [
        ["3", "150.000"],
        ["2", "50.000"],
        ["3", "140.000"],
        ["0", "0.000"],
    ]
    bare = rows_of(runs(db).output)
    assert bare[0] == ["run", "task", "label", "start (UTC)", "end (UTC)", "status"]
    assert len(bare) == 5


def test_every_engine_asked_for_is_a_column_for_each_subject(db):
    # Run 1 observed: gaps 30 and 1,740. WakaTime (900 s) credits 30 and drops the long one.
    result = runs(db, "--observed", "obs", "--engine", "hackatime", "--engine", "wakatime")
    rows = rows_of(result.output)
    assert rows[0][6:] == ["observed n", "observed hackatime s", "observed wakatime s"]
    assert rows[1][6:] == ["3", "150.000", "30.000"]


def test_times_are_shown_in_the_zone(db):
    rows = rows_of(runs(db, "--tz", "Asia/Kolkata").output)
    assert rows[0][3:5] == ["start (Asia/Kolkata)", "end (Asia/Kolkata)"]
    assert rows[1][3:5] == ["2023-11-14 14:30:00", "2023-11-14 15:30:00"]


def test_json_has_the_event_end_and_the_window_end(db):
    data = unwrap(runs(db, "--observed", "obs", "--predicted", "pred", "--json").output, "runs")
    assert [r["run_id"] for r in data] == [
        "20231114T085955Z",
        "20231114T103000Z",
        "20231114T120000Z",
        "20231114T140000Z",
    ]
    crashed = data[2]
    assert (crashed["status"], crashed["end"], crashed["session_id"]) == ("incomplete", None, None)
    assert crashed["window_end"] == epoch("14:00:00")  # the next run's start
    assert crashed["observed"] == {"heartbeats": 3, "credited_s": {"hackatime": 140.0}}
    assert crashed["predicted"] == {"heartbeats": 1, "credited_s": {"hackatime": 0.0}}
    assert (data[0]["label"], data[3]["label"]) == ("autonomous", "prompted")
    assert data[0]["end"] == epoch("10:00:00") == data[0]["window_end"]


def test_the_last_run_with_no_end_has_no_window_end(tmp_path):
    path = tmp_path / "r.duckdb"
    only_open = tmp_path / "open.jsonl"
    only_open.write_text(
        '{"event":"start","run_id":"x","at":"2023-11-14T09:00:00Z","mode":"autonomous"}\n',
        encoding="utf-8",
    )
    runner.invoke(app, ["runs", "load", str(only_open), "--db", str(path)])
    (row,) = unwrap(runs(path, "--json").output, "runs")
    assert (row["end"], row["window_end"], row["status"]) == (None, None, "incomplete")


def test_with_no_runs_saved_it_says_how_to_save_them(tmp_path):
    path = tmp_path / "r.duckdb"
    with closing(connect(path)) as con:
        migrate(con)
    result = runs(path)
    assert result.exit_code == 0
    assert "no runs saved: `heartline runs load runs.jsonl` first." in result.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--observed", "you"], "no heartbeats for subject 'you'"),
        (["--predicted", "you"], "no heartbeats for subject 'you'"),
        (["--engine", "nope"], "unknown engine 'nope'"),
        (["--tz", "Mars/Olympus"], "unknown time zone 'Mars/Olympus'"),
        (["--scope", "nope", "--observed", "obs"], "unknown scope 'nope'"),
    ],
)
def test_a_wrong_choice_is_a_plain_error_with_status_one(db, args, message):
    result = runs(db, *args)
    assert result.exit_code == 1
    assert f"error: {message}" in result.output
