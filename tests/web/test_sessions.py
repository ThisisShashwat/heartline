"""/api/sessions on the synthetic day (docs/sessions.md), which at 900 s has three sessions:

- 0: the first six heartbeats, 420 s of wall time. Hackatime credits the gaps inside it, 30 + 30 +
  30 + 120 + 30 = 240 s, which is 240 / 420 of the wall time.
- 1: three heartbeats 1,200 s apart in all, one of them a write. 120 + 120 = 240 s, 0.2 of 1,200.
- 2: two heartbeats 30 s apart, 30 s credited, 1.0.
Inside sessions that is 510 s, and 240 s are credited for the gaps between them (the 120 s capped
gaps into sessions 1 and 2, and the 0 of the first heartbeat), 750 s in all.
"""

import pytest

START = 1699952400.0


def get(client, **params):
    return client.get("/api/sessions", params=params)


class TestOneEngine:
    @pytest.fixture
    def answer(self, demo_client):
        return get(demo_client, engine="hackatime").json()

    def test_what_was_asked(self, answer):
        assert (answer["subject"], answer["threshold_s"], answer["tz"]) == ("demo", 900.0, "UTC")

    def test_the_engine_with_its_credit_inside_and_between(self, answer):
        assert answer["engines"] == [
            {
                "name": "hackatime",
                "fidelity": "reference-sql",
                "timeout_s": 120.0,
                "inside_s": 510.0,
                "between_s": 240.0,
                "total_s": 750.0,
            }
        ]

    def test_three_sessions_with_their_credit_and_ratio(self, answer):
        found = [
            (s["session"], s["start"] - START, s["wall_s"], s["heartbeats"], s["credited_s"])
            for s in answer["sessions"]
        ]
        assert found == [
            (0, 0, 420.0, 6, {"hackatime": 240.0}),
            (1, 1620, 1200.0, 3, {"hackatime": 240.0}),
            (2, 13620, 30.0, 2, {"hackatime": 30.0}),
        ]
        assert [s["credit_ratio"]["hackatime"] for s in answer["sessions"]] == [240 / 420, 0.2, 1.0]

    def test_writes_and_the_mix(self, answer):
        first, second, third = answer["sessions"]
        assert (first["writes"], first["known_writes"], first["write_ratio"]) == (6, 6, 1.0)
        assert (second["writes"], second["known_writes"]) == (1, 3)
        assert second["write_ratio"] == pytest.approx(1 / 3)
        assert third["projects"] == [{"value": "demo", "heartbeats": 2, "share": 1.0}]
        assert third["languages"] == [{"value": "Python", "heartbeats": 2, "share": 1.0}]


class TestEveryEngine:
    def test_all_three_by_default_in_registry_order(self, demo_client):
        engines = get(demo_client).json()["engines"]
        assert [(e["name"], e["inside_s"] + e["between_s"]) for e in engines] == [
            ("hackatime", 750.0),
            ("wakatime", 1650.0),
            ("wakapi", 450.0),
        ]

    def test_each_session_has_the_credit_of_each_engine(self, demo_client):
        first = get(demo_client).json()["sessions"][0]
        assert (
            set(first["credited_s"])
            == set(first["credit_ratio"])
            == {"hackatime", "wakatime", "wakapi"}
        )

    def test_a_timeout_applies_to_every_engine(self, demo_client):
        engines = get(demo_client, timeout=60).json()["engines"]
        assert {engine["timeout_s"] for engine in engines} == {60.0}


class TestParameters:
    def test_a_lower_threshold_splits_sessions(self, demo_client):
        # At 100 s every gap over 100 s ends a session: 300, 1,200, 600, 600 and 10,800 s.
        sessions = get(demo_client, threshold=100).json()["sessions"]
        assert [s["heartbeats"] for s in sessions] == [4, 2, 1, 1, 1, 2]

    def test_the_window_narrows_the_sessions(self, demo_client):
        sessions = get(demo_client, since=START + 13000).json()["sessions"]
        assert [s["heartbeats"] for s in sessions] == [2]

    def test_the_zone_is_echoed(self, demo_client):
        assert get(demo_client, tz="Asia/Kolkata").json()["tz"] == "Asia/Kolkata"


class TestWhatIsRefused:
    def test_an_unknown_engine_is_a_400_with_the_reason_the_cli_gives(self, demo_client):
        response = get(demo_client, engine="nope")
        assert response.status_code == 400
        assert response.json() == {
            "detail": "unknown engine 'nope', available: hackatime, wakatime, wakapi"
        }

    def test_an_unknown_zone_is_a_400(self, demo_client):
        response = get(demo_client, tz="Nowhere/Land")
        assert response.status_code == 400
        assert "Nowhere/Land" in response.json()["detail"]

    @pytest.mark.parametrize("params", [{"threshold": 0}, {"threshold": -5}, {"timeout": 0}])
    def test_a_number_that_must_be_positive_is_a_422(self, demo_client, params):
        assert get(demo_client, **params).status_code == 422

    def test_a_parameter_it_does_not_have_is_a_422(self, demo_client):
        assert get(demo_client, limit=5).status_code == 422
