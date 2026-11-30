"""/api/runs on tests/fixtures/runs/runs.jsonl and two subjects, as in tests/commands/test_runs.py.

Windows (UTC, 14 November 2023): run 1 09:00 to 10:00, run 2 10:30 to 11:00 (error), run 3 12:00
with no end event so it owns the time until run 4 starts at 14:00, run 4 14:00 to 14:10 (prompted).

Observed heartbeats, credited by Hackatime (120 s cap, the first heartbeat of a window earns 0):
  run 1: 09:00:30, 09:01:00, 09:30:00 -> 0 + 30 + 120 = 150 s.
  run 2: 10:40:00, 10:40:50 -> 0 + 50 = 50 s.        (11:30:00 is in no window)
  run 3: 12:05:00, 12:05:20, 13:00:00 -> 0 + 20 + 120 = 140 s.        run 4: none.
Predicted heartbeats:
  run 1: 09:00:45, 09:02:00 -> 0 + 75 = 75 s.   run 2: none.
  run 3: 12:05:00 -> 0 s.   run 4: 14:05:00, 14:05:30 -> 0 + 30 = 30 s.
"""

import pytest
from fastapi.testclient import TestClient

from heartline.store.connect import connect
from heartline.store.migrate import migrate
from heartline.transcripts.runs import read_runs, save_runs
from heartline.web.app import create_app

START = 1699952400.0  # 09:00:00 UTC
HOUR = 3600.0


def get(client, **params):
    return client.get("/api/runs", params=params)


@pytest.fixture
def answer(runs_client):
    return get(runs_client, observed="obs", predicted="pred", engine="hackatime").json()["runs"]


class TestTheRuns:
    def test_four_runs_in_the_order_of_their_start_events(self, answer):
        assert [run["run_id"] for run in answer] == [
            "20231114T085955Z",
            "20231114T103000Z",
            "20231114T120000Z",
            "20231114T140000Z",
        ]

    def test_label_task_status_and_what_the_end_event_said(self, answer):
        first, second, third, fourth = answer
        assert (first["label"], first["task"], first["status"]) == ("autonomous", "001-first", "ok")
        assert (first["model"], first["session_id"], first["exit_code"]) == (
            "sonnet",
            "aaaaaaaa-0000-4000-8000-000000000001",
            0,
        )
        assert (second["status"], second["exit_code"], second["is_error"]) == ("error", 1, True)
        assert (third["status"], third["session_id"], third["exit_code"]) == (
            "incomplete",
            None,
            None,
        )
        assert (fourth["label"], fourth["model"]) == ("prompted", "opus")

    def test_each_run_owns_a_window_and_the_open_one_runs_to_the_next_start(self, answer):
        windows = [(run["start"], run["end"], run["window_end"]) for run in answer]
        assert windows == [
            (START, START + HOUR, START + HOUR),
            (START + 1.5 * HOUR, START + 2 * HOUR, START + 2 * HOUR),
            (START + 3 * HOUR, None, START + 5 * HOUR),  # no end event: until run 4 starts
            (START + 5 * HOUR, START + 5 * HOUR + 600, START + 5 * HOUR + 600),
        ]

    def test_the_observed_credit_of_each_window(self, answer):
        found = [(run["observed"]["heartbeats"], run["observed"]["credited_s"]) for run in answer]
        assert found == [
            (3, {"hackatime": 150.0}),
            (2, {"hackatime": 50.0}),
            (3, {"hackatime": 140.0}),
            (0, {"hackatime": 0.0}),
        ]

    def test_the_predicted_credit_of_each_window(self, answer):
        found = [(run["predicted"]["heartbeats"], run["predicted"]["credited_s"]) for run in answer]
        assert found == [
            (2, {"hackatime": 75.0}),
            (0, {"hackatime": 0.0}),
            (1, {"hackatime": 0.0}),
            (2, {"hackatime": 30.0}),
        ]


class TestParameters:
    def test_a_subject_not_named_has_no_credit(self, runs_client):
        runs = get(runs_client, observed="obs", engine="hackatime").json()["runs"]
        assert all(run["predicted"] is None for run in runs)
        assert [run["observed"]["heartbeats"] for run in runs] == [3, 2, 3, 0]

    def test_with_no_subject_named_there_is_only_the_runs_list(self, runs_client):
        runs = get(runs_client).json()["runs"]
        assert len(runs) == 4
        assert all(run["observed"] is None and run["predicted"] is None for run in runs)

    def test_hackatime_alone_by_default_and_any_engine_asked_for(self, runs_client):
        runs = get(runs_client, observed="obs").json()["runs"]
        assert set(runs[0]["observed"]["credited_s"]) == {"hackatime"}
        runs = get(runs_client, observed="obs", engine=["wakatime", "wakapi"]).json()["runs"]
        assert set(runs[0]["observed"]["credited_s"]) == {"wakatime", "wakapi"}

    def test_one_timeout_for_every_engine(self, runs_client):
        # At 30 s run 1's gaps of 30 and 1,740 s earn 30 each: 0 + 30 + 30.
        runs = get(runs_client, observed="obs", engine="hackatime", timeout=30).json()["runs"]
        assert runs[0]["observed"]["credited_s"] == {"hackatime": 60.0}

    def test_no_runs_saved_is_an_empty_list(self, empty_client):
        assert get(empty_client).json() == {"schema": "heartline.runs/1", "runs": []}

    def test_the_last_run_with_no_end_owns_the_time_with_no_end(self, tmp_path):
        # `window_end` is infinite here, which JSON cannot hold: it has to come out as null.
        log = tmp_path / "runs.jsonl"
        log.write_text(
            '{"event":"start","run_id":"only","at":"2023-11-14T09:00:00Z","mode":"autonomous"}\n',
            encoding="utf-8",
        )
        path = tmp_path / "open.duckdb"
        with connect(path) as con:
            migrate(con)
            save_runs(con, read_runs(log).runs)
        with TestClient(create_app(path)) as client:
            [run] = get(client).json()["runs"]
        assert (run["run_id"], run["status"], run["end"], run["window_end"]) == (
            "only",
            "incomplete",
            None,
            None,
        )


class TestWhatIsRefused:
    def test_an_unknown_subject_is_a_400(self, runs_client):
        response = get(runs_client, observed="nobody")
        assert response.status_code == 400
        assert "nobody" in response.json()["detail"]

    def test_an_unknown_engine_is_a_400(self, runs_client):
        assert get(runs_client, observed="obs", engine="nope").status_code == 400

    def test_an_unknown_zone_is_a_400(self, runs_client):
        assert get(runs_client, tz="Nowhere/Land").status_code == 400

    @pytest.mark.parametrize("params", [{"since": 0}, {"limit": 3}, {"timeout": 0}])
    def test_a_parameter_it_does_not_have_or_a_bad_timeout_is_a_422(self, runs_client, params):
        assert get(runs_client, **params).status_code == 422
