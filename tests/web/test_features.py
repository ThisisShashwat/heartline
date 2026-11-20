"""/api/features on the synthetic day (docs/durations.md): 11 heartbeats from 09:00:00 UTC on
Tuesday 14 November 2023, which at 900 s make three sessions. Offsets in seconds from 09:00:00:

- session 0: 0, 30, 60, 90, 390, 420 on /src/app.py, app.py, models.py, models.py, models.py,
  views.py, every one a write. Gaps 30, 30, 30, 300, 30.
- session 1: 1,620 (views.py), 2,220 and 2,820 (views.py, not writes). Gaps 600, 600.
- session 2: 13,620 and 13,650 on app.py, writes. One gap of 30.

Session 0, by hand:
  wall 420 s; Hackatime credits 30 + 30 + 30 + 120 + 30 = 240 s, 4/7 of the wall time; WakaTime
  (900 s) and Wakapi (600 s) credit all 420 s. Sorted gaps 30, 30, 30, 30, 300: the median is 30,
  the 90th percentile sits at position 0.9 x 4 = 3.6, 30 + 0.6 x 270 = 192, the 99th at 3.96,
  30 + 0.96 x 270 = 289.2. One gap of 5 is at least 120 s: 0.2. 5 gaps over 7 minutes: 5/7 a
  minute. The gaps' mean is 84 and their sample variance (4 x 54^2 + 216^2) / 4 = 14,580, so the
  spread over the mean is sqrt(14580) / 84.
  3 entities, 2 switches (app to models, models to views, neither a revisit): 2/7 a minute, 0 of
  2 revisited; one extension (.py), so an entropy of 0; no project switch; all writes; no prompts.
  Starts at 09:00 UTC (14:30 in Kolkata), a Tuesday (2), no night heartbeat, one clock hour of 24.
Session 2: 2 heartbeats, wall 30 s, one gap (so no spread: it needs two), 1 gap in half a minute is
  2 a minute, one entity so no switch and no revisit rate, starts 13,620 s in, which is 12:47.
"""

import math

import duckdb
import pytest

from heartline.durations.base import EngineParams
from heartline.features.export import export_features
from heartline.features.groups import all_columns, all_features
from heartline.features.registry import fingerprint
from heartline.store.connect import connect
from heartline.web.routes import features as route

START = 1699952400.0


def get(client, **params):
    return client.get("/api/features", params=params)


def values(client, **params) -> dict:
    answer = get(client, **params).json()
    return {f["name"]: f["value"] for f in answer["features"]}


class TestTheFeaturesOfASession:
    def test_what_was_asked_and_the_registry_that_answered(self, demo_client):
        answer = get(demo_client, session=0).json()
        assert (answer["subject"], answer["session"], answer["threshold_s"], answer["tz"]) == (
            "demo",
            0,
            900.0,
            "UTC",
        )
        assert answer["feature_version"] == fingerprint(all_features(), all_columns())

    def test_every_registered_feature_in_registry_order_with_its_definition(self, demo_client):
        listed = get(demo_client, session=0).json()["features"]
        assert [(f["name"], f["version"], f["dtype"], f["definition"]) for f in listed] == [
            (f.name, f.version, f.dtype, f.definition) for f in all_features()
        ]

    def test_session_zero_has_the_values_worked_out_by_hand(self, demo_client):
        found = values(demo_client, session=0)
        assert found["heartbeats"] == 6
        assert found["wall_s"] == 420
        assert found["credited_s_hackatime"] == 240
        assert found["credited_s_wakatime"] == 420
        assert found["credited_s_wakapi"] == 420
        assert found["credit_ratio_hackatime"] == pytest.approx(4 / 7)
        assert found["credit_ratio_wakatime"] == 1.0
        assert (found["gap_p50_s"], found["gap_p90_s"]) == (30, pytest.approx(192))
        assert found["gap_p99_s"] == pytest.approx(289.2)
        assert found["gap_cv"] == pytest.approx(math.sqrt(14580) / 84)
        assert found["capped_gap_fraction"] == pytest.approx(0.2)
        assert found["rate_per_min"] == pytest.approx(5 / 7)

    def test_session_zero_entities_prompts_and_clock(self, demo_client):
        found = values(demo_client, session=0)
        assert found["distinct_entities"] == 3
        assert found["entity_switches_per_min"] == pytest.approx(2 / 7)
        assert (found["revisit_rate"], found["extension_entropy"], found["project_switches"]) == (
            0.0,
            0.0,
            0,
        )
        assert (found["write_ratio"], found["prompt_count"]) == (1.0, 0)
        assert found["prompt_length_mean"] is None  # no prompt, so no mean
        assert (found["start_hour_local"], found["night_share"]) == (9.0, 0.0)
        assert found["start_weekday_local"] == 2
        assert found["active_hours_fraction"] == pytest.approx(1 / 24)

    def test_a_session_with_one_gap_has_no_spread_and_no_revisit_rate(self, demo_client):
        found = values(demo_client, session=2)
        assert (found["heartbeats"], found["wall_s"], found["gap_p50_s"]) == (2, 30, 30)
        assert found["gap_cv"] is None
        assert found["rate_per_min"] == pytest.approx(2)
        assert (found["distinct_entities"], found["revisit_rate"]) == (1, None)
        assert found["start_hour_local"] == pytest.approx(12 + 47 / 60)

    def test_the_last_session_of_the_subject_is_found_by_its_number(self, demo_client):
        assert values(demo_client, session=1)["heartbeats"] == 3
        assert values(demo_client, session=1)["write_ratio"] == pytest.approx(1 / 3)

    def test_only_the_session_asked_for_is_computed(self, demo_client, monkeypatch):
        # A filter on the output of a window is not taken below it, so asking for one session
        # computed every one (it ran out of memory on 10 million heartbeats, T076): the route cuts
        # the sessions before the windows and the answer is the same.
        asked = []
        real = route.session_features

        def spy(*args, **kwargs):
            asked.append(kwargs.get("sessions"))
            return real(*args, **kwargs)

        monkeypatch.setattr(route, "session_features", spy)
        assert values(demo_client, session=2)["heartbeats"] == 2
        assert asked == [(2, 2)]


class TestWhatChangesTheAnswer:
    def test_the_zone_moves_the_clock_features_and_is_echoed(self, demo_client):
        answer = get(demo_client, session=0, tz="Asia/Kolkata").json()
        assert answer["tz"] == "Asia/Kolkata"
        found = {f["name"]: f["value"] for f in answer["features"]}
        assert (found["start_hour_local"], found["start_weekday_local"]) == (14.5, 2)

    def test_a_lower_threshold_renumbers_the_sessions(self, demo_client):
        # At 100 s the sessions are 4, 2, 1, 1, 1 and 2 heartbeats (tests/web/test_sessions.py).
        assert [values(demo_client, session=n, threshold=100)["heartbeats"] for n in (0, 1, 5)] == [
            4,
            2,
            2,
        ]
        assert get(demo_client, session=0, threshold=100).json()["threshold_s"] == 100.0

    def test_a_window_numbers_the_sessions_inside_it_again(self, demo_client):
        # From 1,000 s in, session 0 is what was session 1.
        found = values(demo_client, session=0, since=START + 1000)
        assert (found["heartbeats"], found["wall_s"]) == (3, 1200)


class TestAgreementWithTheExport:
    @pytest.fixture
    def exported(self, tmp_path, db_file):
        """The Parquet file `heartline features export` writes for `demo`, read back."""
        path = tmp_path / "features.parquet"
        with connect(db_file) as con:
            export_features(con, "demo", path, EngineParams())
        with duckdb.connect() as reader:
            frame = reader.execute(
                "SELECT * EXCLUDE (subject, start_time, end_time, feature_version, "
                "heartline_version) FROM read_parquet(?) ORDER BY session_id",
                [path.as_posix()],
            )
            columns = [c[0] for c in frame.description]
            return [dict(zip(columns, row, strict=True)) for row in frame.fetchall()]

    def test_every_feature_of_every_session_is_what_the_export_wrote(self, exported, client):
        assert len(exported) == 3
        for row in exported:
            found = values(client, subject="demo", session=row["session_id"])
            assert list(found) == [f.name for f in all_features()]
            for name, value in found.items():
                assert value == pytest.approx(row[name]), (row["session_id"], name)


class TestWhatIsRefused:
    def test_a_session_the_subject_does_not_have_is_a_400_that_says_so(self, demo_client):
        response = get(demo_client, session=3)
        assert response.status_code == 400
        assert response.json() == {
            "detail": "subject 'demo' has no session 3 at a threshold of 900 s"
        }

    def test_a_session_number_is_required_and_not_negative(self, demo_client):
        assert get(demo_client).status_code == 422
        assert get(demo_client, session=-1).status_code == 422
        assert get(demo_client, session="x").status_code == 422

    def test_an_unknown_subject_is_a_400(self, client):
        response = get(client, session=0, subject="nobody")
        assert response.status_code == 400
        assert "nobody" in response.json()["detail"]

    def test_two_subjects_and_none_named_is_a_400(self, client):
        response = get(client, session=0)
        assert response.status_code == 400
        assert "demo" in response.json()["detail"]

    def test_an_unknown_zone_is_a_400(self, demo_client):
        response = get(demo_client, session=0, tz="Nowhere/Land")
        assert response.status_code == 400
        assert "Nowhere/Land" in response.json()["detail"]

    @pytest.mark.parametrize("params", [{"threshold": 0}, {"threshold": -5}])
    def test_a_threshold_that_is_not_positive_is_a_422(self, demo_client, params):
        assert get(demo_client, session=0, **params).status_code == 422

    def test_a_parameter_it_does_not_have_is_a_422(self, demo_client):
        assert get(demo_client, session=0, limit=5).status_code == 422
