"""/api/flags on the flags example of docs/flags.md (docs/examples/synthetic-flags.json).

It has a heartbeat at 1699952430 (09:00:30) that is 630 s later than its `created_at`, so
`future_time` finds it at its default tolerance of 300 s, and one at 1699952490 whose `created_at`
is 172,801 s (48.0 h and a second) after its time, so `late_arrival` finds it at one day.
"""

import json

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from factories import EPOCH, heartbeat
from heartline.cli import app
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from heartline.web.app import create_app

THREE = ["future_time", "late_arrival", "whole_second_times"]


def get(client, **params):
    return client.get("/api/flags", params=params)


class TestTheAnswer:
    def test_the_fixed_sentence_and_what_the_run_looked_at(self, flags_client):
        answer = get(flags_client, flag=THREE).json()
        assert answer["note"] == NOT_A_VERDICT
        assert (answer["subject"], answer["scope"], answer["window"]) == ("demo", "all", None)
        assert answer["session_threshold_s"] == 900.0

    def test_future_time_finds_the_heartbeat_630_s_ahead(self, flags_client):
        found = get(flags_client, flag=THREE).json()["flags"][0]
        assert (found["id"], found["settings"], found["evidence_count"]) == (
            "future_time",
            {"tolerance_s": 300.0},
            1,
        )
        assert found["evidence"] == [
            {
                "seq": 2,
                "start_time": 1699952430.0,
                "end_time": 1699952430.0,
                "value": 630.0,
                "detail": "time is 630.0 s after created_at, when the server received it",
            }
        ]

    def test_late_arrival_finds_the_one_that_came_48_hours_late(self, flags_client):
        found = get(flags_client, flag=THREE).json()["flags"][1]
        assert (found["id"], found["settings"], found["evidence_count"]) == (
            "late_arrival",
            {"min_lag_s": 86400.0},
            1,
        )
        [row] = found["evidence"]
        assert (row["start_time"], row["value"]) == (1699952490.0, 172801.0)
        assert row["detail"] == "created_at is 48.0 h after time (category ai coding)"

    def test_a_flag_with_nothing_is_listed_with_its_settings(self, flags_client):
        found = get(flags_client, flag=THREE).json()["flags"][2]
        assert (found["id"], found["evidence_count"], found["evidence"]) == (
            "whole_second_times",
            0,
            [],
        )
        assert found["settings"] == {"fraction_share": 0.9, "min_rows": 20.0}

    def test_each_flag_says_what_else_could_explain_it(self, flags_client):
        for found in get(flags_client).json()["flags"]:
            assert found["caveat"], found["id"]
            assert found["description"], found["id"]

    def test_every_flag_by_default_in_registry_order(self, flags_client):
        ids = [found["id"] for found in get(flags_client).json()["flags"]]
        assert ids == [flag.id for flag in all_flags()]
        assert len(ids) == len(set(ids))


class TestParameters:
    def test_the_window_is_start_included_and_end_excluded(self, flags_client):
        # The 630 s heartbeat is at 1699952430: an `until` of that time leaves it out.
        answer = get(flags_client, flag="future_time", until=1699952430).json()
        assert answer["window"] == [None, 1699952430.0]
        assert answer["flags"][0]["evidence_count"] == 0
        answer = get(flags_client, flag="future_time", since=1699952430).json()
        assert answer["window"] == [1699952430.0, None]
        assert answer["flags"][0]["evidence_count"] == 1

    def test_the_limit_caps_the_rows_shown_and_not_the_count(self, tmp_path):
        # Seven heartbeats, each received two days after its time: seven rows of `late_arrival`
        # evidence, of which the default limit of 5 shows five.
        path = tmp_path / "late.duckdb"
        with connect(path) as con:
            migrate(con)
            rows = [
                heartbeat(time=EPOCH + n, entity=f"/f{n}.py", created_at=EPOCH + n + 172_800)
                for n in range(7)
            ]
            insert_batch(con, create_import(con, "me", "hackatime-export"), "me", rows)
        with TestClient(create_app(path)) as client:
            shown = {
                limit: get(client, flag="late_arrival", **limit_param).json()["flags"][0]
                for limit, limit_param in ((5, {}), (2, {"limit": 2}), (7, {"limit": 7}))
            }
        assert {limit: len(found["evidence"]) for limit, found in shown.items()} == {
            5: 5,
            2: 2,
            7: 7,
        }
        assert {found["evidence_count"] for found in shown.values()} == {7}
        assert [row["start_time"] for row in shown[2]["evidence"]] == [
            EPOCH,
            EPOCH + 1,
        ]  # in time order

    def test_a_scope_narrows_what_is_looked_at(self, flags_client):
        # The late heartbeat is `ai coding`, so `no_ai_coding` leaves it out.
        answer = get(flags_client, flag="late_arrival", scope="no_ai_coding").json()
        assert (answer["scope"], answer["flags"][0]["evidence_count"]) == ("no_ai_coding", 0)

    def test_the_session_threshold_is_echoed(self, flags_client):
        assert get(flags_client, threshold=60).json()["session_threshold_s"] == 60.0

    def test_it_is_what_the_command_prints_as_json(self, flags_client, flags_file):
        # One mapping for both, so the dashboard and `heartline flags --json` cannot disagree.
        selected = ["--flag", "future_time", "--flag", "late_arrival"]
        printed = CliRunner().invoke(app, ["flags", "--json", *selected, "--db", str(flags_file)])
        assert printed.exit_code == 0, printed.output
        served = get(flags_client, flag=["future_time", "late_arrival"]).json()
        assert served == json.loads(printed.output)


class TestOneSession:
    """Two sessions at the default 900 s, E being `EPOCH`:

    - session 0: E, E+30, E+60. The one at E has a `created_at` 1,000 s before it: `future_time`.
    - session 1: E+10,000, E+10,030, E+10,060. The first is 1,000 s ahead (`future_time`), the last
      was received two days later (`late_arrival`).
    So the subject has 2 `future_time` rows and 1 `late_arrival`, and a session has its own.
    """

    @pytest.fixture
    def client(self, tmp_path):
        path = tmp_path / "two.duckdb"
        with connect(path) as con:
            migrate(con)
            rows = [
                heartbeat(time=EPOCH, entity="/a.py", created_at=EPOCH - 1000),
                heartbeat(time=EPOCH + 30, entity="/a.py", created_at=EPOCH + 31),
                heartbeat(time=EPOCH + 60, entity="/a.py", created_at=EPOCH + 61),
                heartbeat(time=EPOCH + 10_000, entity="/b.py", created_at=EPOCH + 9_000),
                heartbeat(time=EPOCH + 10_030, entity="/b.py", created_at=EPOCH + 10_031),
                heartbeat(time=EPOCH + 10_060, entity="/b.py", created_at=EPOCH + 10_060 + 172_800),
            ]
            insert_batch(con, create_import(con, "me", "hackatime-export"), "me", rows)
        with TestClient(create_app(path)) as client:
            yield client

    def counts(self, client, **params):
        found = get(client, flag=["future_time", "late_arrival"], **params).json()
        return {f["id"]: f["evidence_count"] for f in found["flags"]}

    def test_without_a_session_it_is_all_the_evidence_and_no_span(self, client):
        answer = get(client, flag=["future_time", "late_arrival"]).json()
        assert answer["evidence_span"] is None
        assert self.counts(client) == {"future_time": 2, "late_arrival": 1}

    def test_a_session_has_only_its_own_evidence_and_its_span_is_said(self, client):
        assert self.counts(client, session=0) == {"future_time": 1, "late_arrival": 0}
        assert self.counts(client, session=1) == {"future_time": 1, "late_arrival": 1}
        assert get(client, session=0).json()["evidence_span"] == [EPOCH, EPOCH + 60]
        assert get(client, session=1).json()["evidence_span"] == [EPOCH + 10_000, EPOCH + 10_060]

    def test_the_evidence_shown_is_the_sessions_even_when_the_limit_would_hide_it(self, client):
        # With a limit of 1 the first `future_time` row of the subject is session 0's; session 1's
        # row is only reachable through its span.
        found = get(client, flag="future_time", session=1, limit=1).json()["flags"][0]
        assert [row["start_time"] for row in found["evidence"]] == [EPOCH + 10_000]

    def test_the_threshold_decides_which_heartbeats_a_session_holds(self, client):
        # At 20,000 s the six heartbeats are one session.
        assert self.counts(client, session=0, threshold=20_000) == {
            "future_time": 2,
            "late_arrival": 1,
        }
        assert get(client, session=1, threshold=20_000).status_code == 400

    def test_a_session_the_subject_does_not_have_is_a_400_that_says_so(self, client):
        response = get(client, session=2)
        assert response.status_code == 400
        assert response.json() == {
            "detail": "subject 'me' has no session 2 at a threshold of 900 s"
        }

    def test_a_negative_session_is_a_422(self, client):
        assert get(client, session=-1).status_code == 422


class TestWhatIsRefused:
    def test_an_unknown_flag_is_a_400_that_lists_the_flags(self, flags_client):
        response = get(flags_client, flag="nope")
        assert response.status_code == 400
        assert response.json()["detail"].startswith("unknown flag 'nope', available: future_time")

    def test_an_unknown_zone_is_a_400(self, flags_client):
        assert get(flags_client, tz="Nowhere/Land").status_code == 400

    @pytest.mark.parametrize(
        "params", [{"limit": 0}, {"limit": 1001}, {"threshold": 0}, {"engine": "hackatime"}]
    )
    def test_a_value_out_of_range_or_a_parameter_it_does_not_have_is_a_422(
        self, flags_client, params
    ):
        assert get(flags_client, **params).status_code == 422
