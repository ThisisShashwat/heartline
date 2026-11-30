"""When a synthetic heartbeat is stored, by the tool that sent it (backlog T114).

The lag of an editor's heartbeat is one second, an agent's is a minute or more with a median near
two, and drawing it leaves everything else a profile writes as it was: the profile's random stream
is not shared with the lags.
"""

import json
import random
import statistics
from datetime import date, datetime

import pytest

from heartline.synth import source
from heartline.synth.generator import PROFILES, export_rows, midnight
from heartline.synth.rows import CREATED_AFTER_S, export_row

START = date(2024, 1, 1)
NEW_FIELDS = {"created_at", "updated_at"}


def lag_of(row) -> int:
    return round(
        datetime.fromisoformat(row["created_at"]).timestamp()
        - datetime.fromisoformat(row["time"]).timestamp()
    )


def agent(**fields):
    return {"time": 100, "editor": "claude-code"} | fields


class TestTheLag:
    def test_an_editor_s_heartbeat_is_stored_one_second_later(self):
        rng = random.Random(0)
        assert source.EDITOR_LAG_S == CREATED_AFTER_S == 1
        assert {source.lag_s(rng, beat) for beat in ({"time": 1}, {"editor": "vscode"})} == {1}

    def test_an_agent_s_is_never_under_a_minute(self):
        rng = random.Random(1)
        assert min(source.lag_s(rng, agent()) for _ in range(5000)) >= 60

    def test_an_agent_s_median_is_near_two_minutes(self):
        rng = random.Random(2)
        lags = [source.lag_s(rng, agent()) for _ in range(5000)]
        assert 115 <= statistics.median(lags) <= 125

    def test_an_agent_s_lag_has_a_tail_and_is_in_whole_seconds(self):
        rng = random.Random(3)
        lags = [source.lag_s(rng, agent()) for _ in range(5000)]
        assert max(lags) > 300
        assert all(isinstance(lag, int) for lag in lags)

    def test_the_same_seed_gives_the_same_lags(self):
        first = [source.lag_s(source.arrivals(4), agent()) for _ in range(5)]
        assert first == [source.lag_s(source.arrivals(4), agent()) for _ in range(5)]
        assert source.arrivals(4).random() != source.arrivals(5).random()

    def test_an_editor_s_heartbeat_draws_nothing(self):
        """So a human profile's lags cannot move when another profile's rows change."""
        rng = source.arrivals(6)
        before = rng.getstate()
        source.lag_s(rng, {"time": 1})
        assert rng.getstate() == before


@pytest.fixture(scope="module")
def rows():
    """The export rows of each profile, seed 1, two days."""
    return {p: list(export_rows(p, 2, 1, START)) for p in PROFILES}


class TestWhatTheProfilesWrite:
    def test_a_human_profile_s_rows_are_all_stored_a_second_later(self, rows):
        assert {lag_of(row) for row in rows["human"]} == {1}

    @pytest.mark.parametrize("profile", ["autonomous", "prompted"])
    def test_an_agent_profile_s_ai_rows_are_stored_a_minute_or_more_later(self, rows, profile):
        lags = [lag_of(row) for row in rows[profile] if row["editor"] == "claude-code"]
        assert lags
        assert min(lags) >= 60
        assert 100 <= statistics.median(lags) <= 140

    def test_the_prompted_profile_s_hand_edits_are_an_editor_s(self, rows):
        edits = [row for row in rows["prompted"] if row["human_line_changes"] is not None]
        assert edits
        assert {lag_of(row) for row in edits} == {1}
        assert all(row["lineno"] is not None for row in edits)

    @pytest.mark.parametrize("profile", list(PROFILES))
    def test_nothing_but_the_two_stored_times_depends_on_the_lag(self, profile):
        """The rows with the lag left at what every row had before are the rows with it drawn,
        less `created_at` and `updated_at`: the profile's random stream is not shared."""
        beats = PROFILES[profile].beats(random.Random(1), midnight(START), 2)
        plain = [export_row(n, beat) for n, beat in enumerate(beats, 1)]
        drawn = list(export_rows(profile, 2, 1, START))
        assert len(plain) == len(drawn)
        for old, new in zip(plain, drawn, strict=True):
            assert {k: v for k, v in old.items() if k not in NEW_FIELDS} == {
                k: v for k, v in new.items() if k not in NEW_FIELDS
            }

    def test_the_stored_time_is_never_before_the_time(self, rows):
        assert all(lag_of(row) >= 1 for profile in rows for row in rows[profile])
        assert json.dumps(rows["human"][0])  # a row stays plain JSON
