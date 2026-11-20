"""A subject's row follows the options the way the per-subject builders do (T078).

The default run is UTC, every scope, no window, no timeout and 900 s. Each case here changes one
option for one subject of the cohort fixture and compares the row with the builders given the same
option: a zone moves a heartbeat to another local day, a scope and a window narrow the heartbeats
before anything is measured, a timeout changes the credit and not the features, and a threshold
cuts the sessions elsewhere.
"""

import pytest

from cohort.oracle import assert_row, expected_values
from heartline.cohort.subject import subject_values
from heartline.durations.base import EngineParams
from heartline.features.groups import all_features
from heartline.flags.rules import all_flags
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S
from heartline.store.connect import connect

SUBJECT = "autonomous-2"
ONE_DAY = 86_400

CASES = {
    "kolkata": (EngineParams(tz="Asia/Kolkata"), DEFAULT_THRESHOLD_S),
    "auckland": (EngineParams(tz="Pacific/Auckland"), DEFAULT_THRESHOLD_S),
    "timeout": (EngineParams(timeout_s=60.0), DEFAULT_THRESHOLD_S),
    "scope": (EngineParams(scope="coding_only"), DEFAULT_THRESHOLD_S),
    "threshold": (EngineParams(), 120.0),
    "grouped": (EngineParams(group_by=("project",)), DEFAULT_THRESHOLD_S),
}


@pytest.fixture(scope="module")
def big(cohort):
    connection = connect(cohort.path, read_only=True)
    yield connection
    connection.close()


def values(con, params, threshold_s):
    row = subject_values(con, SUBJECT, params, all_features(), all_flags(), threshold_s)
    return row, expected_values(con, SUBJECT, params, all_features(), threshold_s)


@pytest.mark.parametrize("case", CASES)
def test_the_row_follows_the_option(big, case):
    params, threshold_s = CASES[case]
    actual, expected = values(big, params, threshold_s)
    assert_row(actual, expected)


def test_a_window_narrows_every_part_of_the_row(big):
    (first,) = big.execute(
        "SELECT min(time) FROM heartbeats WHERE subject = ?", [SUBJECT]
    ).fetchone()
    params = EngineParams(window=(first + ONE_DAY, first + 2 * ONE_DAY))
    actual, expected = values(big, params, DEFAULT_THRESHOLD_S)
    assert_row(actual, expected)
    whole, _ = values(big, EngineParams(), DEFAULT_THRESHOLD_S)
    assert 0 < actual["heartbeats"] < whole["heartbeats"]
    assert actual["first_time"] >= first + ONE_DAY


def test_the_zone_changes_the_days_and_nothing_that_is_not_about_days(big):
    utc, _ = values(big, EngineParams(), DEFAULT_THRESHOLD_S)
    kolkata, _ = values(big, EngineParams(tz="Asia/Kolkata"), DEFAULT_THRESHOLD_S)
    assert kolkata["heartbeats"] == utc["heartbeats"]
    assert kolkata["sessions"] == utc["sessions"]
    assert kolkata["credited_s_hackatime"] == utc["credited_s_hackatime"]


def test_a_timeout_changes_the_credit_and_not_the_features(big):
    default, _ = values(big, EngineParams(), DEFAULT_THRESHOLD_S)
    short, _ = values(big, EngineParams(timeout_s=30.0), DEFAULT_THRESHOLD_S)
    assert short["credited_s_hackatime"] < default["credited_s_hackatime"]
    # the features credit each engine at its own default whatever timeout is asked for (features.md)
    assert short["credited_s_hackatime_p50"] == default["credited_s_hackatime_p50"]
