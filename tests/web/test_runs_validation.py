"""/api/runs/validation on the dataset of tests/commands/test_runs_validate.py (14 November 2023).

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

Pairs at 10 s (the arithmetic is in the command test): run 1 pairs 2 of 4 and 4 (precision and
recall 0.5; session 3 the run's, 1 another, 1 none, so 2 of 5 = 0.4 unattributed and the key does
not hold), run 2 pairs 2 of 2 and 2 (the key holds), run 3 has one observed and nothing predicted
(precision null, recall 0, no session id so no key), run 4 has two predicted and nothing observed
(precision 0, recall null, no evidence for the key).

Hackatime credit (120 s cap), all categories: run 1 observed 30 + 120 + 120 + 120 = 390 s with
(1,740 - 120) + 2 x (600 - 120) = 2,580 s lost to the cap, predicted 25 + 120 + 120 = 265 s with
2,400 s lost; run 2 50 s observed and 60 s predicted; run 3 0 and 0; run 4 0 and 30 s.
"""

import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app as cli
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from heartline.web.app import create_app

FIXTURE = Path(__file__).parents[1] / "fixtures" / "runs" / "runs.jsonl"
SESSION_1 = "aaaaaaaa-0000-4000-8000-000000000001"
SESSION_2 = "aaaaaaaa-0000-4000-8000-000000000002"
BOTH = {"observed": "obs", "predicted": "pred", "tolerance": 10}
runner = CliRunner(env={"COLUMNS": "300"})


def epoch(clock):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


def row(clock, entity, category="ai coding", session=None):
    return heartbeat(time=epoch(clock), entity=entity, category=category, ai_session=session)


def put(con, subject, rows):
    import_id = create_import(con, subject, "hackatime-export")
    insert_batch(con, import_id, subject, rows)


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "validation.duckdb"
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
    loaded = runner.invoke(cli, ["runs", "load", str(FIXTURE), "--db", str(path)])
    assert loaded.exit_code == 0, loaded.output
    return path


@pytest.fixture
def client(db):
    with TestClient(create_app(db)) as client:
        yield client


def get(client, **params):
    return client.get("/api/runs/validation", params=params)


@pytest.fixture
def answer(client):
    response = get(client, **BOTH)
    assert response.status_code == 200, response.text
    return response.json()["runs"]


class TestThePairs:
    def test_four_runs_in_the_order_of_their_start_events(self, answer):
        assert [run["run_id"] for run in answer] == [
            "20231114T085955Z",
            "20231114T103000Z",
            "20231114T120000Z",
            "20231114T140000Z",
        ]

    def test_label_task_status_window_and_tolerance(self, answer):
        first, _, crashed, _ = answer
        assert (first["label"], first["task"], first["status"]) == ("autonomous", "001-first", "ok")
        assert (first["start"], first["window_end"], first["tolerance_s"]) == (
            epoch("09:00:00"),
            epoch("10:00:00"),
            10.0,
        )
        assert (crashed["status"], crashed["window_end"]) == ("incomplete", epoch("14:00:00"))

    def test_the_matching_of_each_run(self, answer):
        assert [run["matching"] for run in answer] == [
            {"predicted": 4, "observed": 4, "matched": 2, "precision": 0.5, "recall": 0.5},
            {"predicted": 2, "observed": 2, "matched": 2, "precision": 1.0, "recall": 1.0},
            {"predicted": 0, "observed": 1, "matched": 0, "precision": None, "recall": 0.0},
            {"predicted": 2, "observed": 0, "matched": 0, "precision": 0.0, "recall": None},
        ]

    def test_a_larger_tolerance_pairs_the_late_heartbeat(self, client):
        # At 30 s the 09:30:20 prediction pairs with 09:30:00: 3 of 4 on each side in run 1.
        first = get(client, observed="obs", predicted="pred", tolerance=30).json()["runs"][0]
        assert first["matching"]["matched"] == 3
        assert first["tolerance_s"] == 30.0

    def test_the_default_tolerance_is_a_minute(self, client):
        first = get(client, observed="obs", predicted="pred").json()["runs"][0]
        assert (first["tolerance_s"], first["matching"]["matched"]) == (60.0, 3)


class TestTheSessionKey:
    def test_each_run_counts_its_heartbeats_by_session(self, answer):
        assert [run["session"] for run in answer] == [
            {
                "session_id": SESSION_1,
                "window": 5,
                "same": 3,
                "other": 1,
                "none": 1,
                "unattributed_share": 0.4,
                "holds": False,
            },
            {
                "session_id": SESSION_2,
                "window": 2,
                "same": 2,
                "other": 0,
                "none": 0,
                "unattributed_share": 0.0,
                "holds": True,
            },
            None,  # no end event, so no session id to compare with
            {
                "session_id": "aaaaaaaa-0000-4000-8000-000000000004",
                "window": 0,
                "same": 0,
                "other": 0,
                "none": 0,
                "unattributed_share": None,
                "holds": None,  # nothing to say either way
            },
        ]


class TestTheCredit:
    def test_credit_and_the_seconds_lost_by_cause_of_each_side(self, answer):
        # Every outcome of the engine is listed, so the first heartbeat of the window ("first") and
        # a gap credited in full ("joined") are there with nothing lost.
        first = answer[0]
        assert first["observed"] == {
            "hackatime": {
                "heartbeats": 5,
                "credited_s": 390.0,
                "lost_s": {"first": 0.0, "capped": 2580.0, "joined": 0.0},
            }
        }
        assert first["predicted"]["hackatime"]["credited_s"] == 265.0
        assert first["predicted"]["hackatime"]["lost_s"]["capped"] == 2400.0

    def test_every_run_credits_each_side_in_its_own_window(self, answer):
        credited = [
            (
                run["observed"]["hackatime"]["credited_s"],
                run["predicted"]["hackatime"]["credited_s"],
            )
            for run in answer
        ]
        assert credited == [(390.0, 265.0), (50.0, 60.0), (0.0, 0.0), (0.0, 30.0)]

    def test_every_engine_asked_for_is_on_both_sides(self, client):
        # Predicted, run 1: WakaTime (900 s) credits 25 and 880 and drops the 1,760 s gap, and says
        # so under `dropped`.
        first = get(client, **BOTH, engine=["hackatime", "wakatime"]).json()["runs"][0]
        assert set(first["observed"]) == set(first["predicted"]) == {"hackatime", "wakatime"}
        assert first["observed"]["wakatime"]["credited_s"] == 1230.0
        assert first["predicted"]["wakatime"]["credited_s"] == 905.0
        assert first["predicted"]["wakatime"]["lost_s"]["dropped"] == 1760.0


class TestOneMappingForTheCommandAndTheApi:
    @pytest.mark.parametrize(
        ("command", "query"),
        [
            ([], {}),
            (["--tolerance", "10"], {"tolerance": 10}),
            (
                ["--engine", "hackatime", "--engine", "wakatime"],
                {"engine": ["hackatime", "wakatime"]},
            ),
            (["--tz", "Asia/Kolkata"], {"tz": "Asia/Kolkata"}),
        ],
    )
    def test_the_json_of_the_command_is_the_answer(self, db, client, command, query):
        subjects = ["--observed", "obs", "--predicted", "pred"]
        printed = runner.invoke(
            cli, ["runs", "validate", *subjects, *command, "--json", "--db", str(db)]
        )
        assert printed.exit_code == 0, printed.output
        served = get(client, observed="obs", predicted="pred", **query)
        assert served.json() == json.loads(printed.output)


class TestTheZone:
    def test_it_changes_nothing_because_every_time_is_epoch_seconds(self, client, answer):
        # The command's `--tz` only picks the zone its table prints in. The API keeps the parameter
        # so that a client can pass the command's options through, and still checks the name.
        served = get(client, **BOTH, tz="Asia/Kolkata").json()["runs"]
        assert served == answer


class TestWhatIsEmptyOrOpen:
    def test_no_runs_saved_is_an_empty_list(self, tmp_path):
        path = tmp_path / "bare.duckdb"
        with closing(connect(path)) as con:
            migrate(con)
            put(con, "obs", [row("09:00:30", "/a.py")])
            put(con, "pred", [row("09:00:30", "/a.py")])
        with TestClient(create_app(path)) as client:
            assert get(client, **BOTH).json() == {
                "schema": "heartline.runs-validation/1",
                "runs": [],
            }

    def test_the_last_run_with_no_end_owns_the_time_with_no_end(self, tmp_path):
        # `window_end` is infinite here, which JSON cannot hold: it has to come out as null.
        log = tmp_path / "runs.jsonl"
        log.write_text(
            '{"event":"start","run_id":"only","at":"2023-11-14T09:00:00Z","mode":"autonomous"}\n',
            encoding="utf-8",
        )
        path = tmp_path / "open.duckdb"
        with closing(connect(path)) as con:
            migrate(con)
            put(con, "obs", [row("09:00:30", "/a.py")])
            put(con, "pred", [row("09:00:30", "/a.py")])
        loaded = runner.invoke(cli, ["runs", "load", str(log), "--db", str(path)])
        assert loaded.exit_code == 0, loaded.output
        with TestClient(create_app(path)) as client:
            [run] = get(client, **BOTH).json()["runs"]
        assert (run["run_id"], run["window_end"], run["session"]) == ("only", None, None)
        assert run["matching"]["matched"] == 1


class TestWhatIsRefused:
    def test_an_unknown_subject_is_a_400(self, client):
        response = get(client, observed="nobody", predicted="pred")
        assert response.status_code == 400
        assert "nobody" in response.json()["detail"]

    def test_an_unknown_engine_is_a_400(self, client):
        assert get(client, **BOTH, engine="nope").status_code == 400

    def test_an_unknown_zone_is_a_400(self, client):
        assert get(client, **BOTH, tz="Nowhere/Land").status_code == 400

    @pytest.mark.parametrize("missing", ["observed", "predicted"])
    def test_both_subjects_are_required(self, client, missing):
        params = {key: value for key, value in BOTH.items() if key != missing}
        assert get(client, **params).status_code == 422

    @pytest.mark.parametrize(
        "params", [{"tolerance": 0}, {"tolerance": -5}, {"since": 0}, {"scope": "all"}]
    )
    def test_a_bad_tolerance_or_a_parameter_it_does_not_have_is_a_422(self, client, params):
        assert get(client, observed="obs", predicted="pred", **params).status_code == 422
