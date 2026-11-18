"""/api/durations on the synthetic day (docs/durations.md): its 10 gaps add up to 13,650 s, and
Hackatime credits 750 s of them at 120 s, WakaTime 1,650 s at 900 s and Wakapi 450 s at 600 s, so
12,900, 12,000 and 13,200 s are lost."""

import pytest

START = 1699952400.0


def get(client, **params):
    return client.get("/api/durations", params=params)


def by_engine(answer):
    return {engine["engine"]: engine for engine in answer["engines"]}


class TestTotals:
    def test_every_engine_by_default_with_its_credit_and_loss(self, demo_client):
        answer = get(demo_client).json()
        assert (answer["subject"], answer["tz"]) == ("demo", "UTC")
        assert [engine["engine"] for engine in answer["engines"]] == [
            "hackatime",
            "wakatime",
            "wakapi",
        ]
        found = {
            name: (e["total"]["heartbeats"], e["total"]["credited_s"], e["total"]["lost_s"])
            for name, e in by_engine(answer).items()
        }
        assert found == {
            "hackatime": (11, 750.0, 12900.0),
            "wakatime": (11, 1650.0, 12000.0),
            "wakapi": (11, 450.0, 13200.0),
        }

    def test_the_server_total_is_the_whole_second(self, demo_client):
        answer = by_engine(get(demo_client).json())
        assert [
            answer[name]["total"]["server_s"] for name in ("hackatime", "wakatime", "wakapi")
        ] == [
            750,
            1650,
            450,
        ]

    def test_the_trust_label_the_timeout_and_the_description(self, demo_client):
        answer = by_engine(get(demo_client).json())
        assert [(answer[n]["fidelity"], answer[n]["timeout_s"]) for n in answer] == [
            ("reference-sql", 120.0),
            ("documented", 900.0),
            ("reference-code", 600.0),
        ]
        assert "Hackatime's own queries" in answer["hackatime"]["description"]
        assert answer["hackatime"]["grouping"]

    def test_engines_come_in_the_order_asked_for(self, demo_client):
        answer = get(demo_client, engine=["wakapi", "hackatime"]).json()
        assert [engine["engine"] for engine in answer["engines"]] == ["wakapi", "hackatime"]

    def test_one_timeout_for_every_engine(self, demo_client):
        # At 30 s every gap of 30 s counts and a longer one counts 30: 5 x 30 + 5 x 30 = 300 s.
        answer = get(demo_client, engine="hackatime", timeout=30).json()
        assert answer["engines"][0]["timeout_s"] == 30.0
        assert answer["engines"][0]["total"]["credited_s"] == 300.0

    def test_the_window_narrows_before_gaps_are_measured(self, demo_client):
        # The first three heartbeats, 30 s apart: 0 + 30 + 30.
        answer = get(demo_client, engine="hackatime", until=START + 90).json()
        assert answer["engines"][0]["total"] == {
            "heartbeats": 3,
            "credited_s": 60.0,
            "server_s": 60,
            "lost_s": 0.0,
        }


class TestGroups:
    def test_no_groups_unless_asked(self, demo_client):
        engine = get(demo_client, engine="hackatime").json()["engines"][0]
        assert (engine["group_by"], engine["groups"]) == ([], [])

    def test_by_project(self, demo_client):
        engine = get(demo_client, engine="hackatime", group_by="project").json()["engines"][0]
        assert engine["group_by"] == ["project"]
        assert engine["groups"] == [
            {
                "group": {"project": "demo"},
                "heartbeats": 11,
                "credited_s": 750.0,
                "server_s": 750,
                "lost_s": 12900.0,
            }
        ]

    def test_by_day_in_a_zone(self, demo_client):
        # 09:00 to 12:47 UTC is 14:30 to 18:17 on 14 November in Kolkata, and the same day in UTC.
        answer = get(demo_client, engine="hackatime", group_by="day", tz="Asia/Kolkata").json()
        assert answer["tz"] == "Asia/Kolkata"
        [group] = answer["engines"][0]["groups"]
        assert (group["group"], group["credited_s"]) == ({"day": "2023-11-14"}, 750.0)

    def test_a_group_with_no_value_is_null(self, client):
        # `mixed` has a heartbeat with no category.
        engine = get(client, subject="mixed", engine="hackatime", group_by="category").json()
        values = [group["group"]["category"] for group in engine["engines"][0]["groups"]]
        assert None in values
        assert {"coding", "ai coding"} <= set(values)

    def test_two_columns(self, demo_client):
        params = {"engine": "hackatime", "group_by": ["project", "language"]}
        [group] = get(demo_client, **params).json()["engines"][0]["groups"]
        assert group["group"] == {"project": "demo", "language": "Python"}


class TestWhatIsRefused:
    def test_an_unknown_engine(self, demo_client):
        response = get(demo_client, engine="nope")
        assert response.status_code == 400
        assert "unknown engine 'nope'" in response.json()["detail"]

    def test_a_column_it_cannot_group_by(self, demo_client):
        response = get(demo_client, group_by="time")
        assert response.status_code == 400
        assert "cannot group by" in response.json()["detail"]

    def test_a_timeout_that_is_not_positive(self, demo_client):
        assert get(demo_client, timeout=0).status_code == 422

    def test_two_subjects_and_none_named(self, client):
        response = get(client)
        assert response.status_code == 400
        assert "demo, mixed" in response.json()["detail"]

    @pytest.mark.parametrize("params", [{"threshold": 900}, {"limit": 3}])
    def test_a_parameter_it_does_not_have_is_a_422(self, demo_client, params):
        assert get(demo_client, **params).status_code == 422
