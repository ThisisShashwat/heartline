"""Predicted against observed heartbeats: matching, precision and recall, the session key and the
credit of each side, per run window.

The matching goldens are small lists; a Hypothesis test holds the pairing to a brute-force optimum.
The run scenario is worked out by hand in `run_one` below, on the runs of tests/fixtures/runs/.
"""

from datetime import UTC, datetime
from functools import cache
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from factories import heartbeat
from heartline.durations.base import EngineParams
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.transcripts.runs import read_runs, save_runs
from heartline.transcripts.verify import (
    Beat,
    Matching,
    SessionKey,
    match_beats,
    validate_runs,
)

RUNS = Path(__file__).parents[1] / "fixtures" / "runs" / "runs.jsonl"
SESSION = "aaaaaaaa-0000-4000-8000-000000000001"  # the session id of run 001 in the fixture


def beat(time, entity="/a.py", kind="file"):
    return Beat(float(time), kind, entity)


def count(predicted, observed, tolerance):
    return match_beats(predicted, observed, tolerance)


def test_identical_lists_match_completely():
    beats = [beat(0), beat(10), beat(20, "/b.py")]
    found = count(beats, beats, 1)
    assert found == Matching(3, 3, 3)
    assert (found.precision, found.recall) == (1.0, 1.0)


def test_extra_predicted_heartbeats_lower_precision_and_not_recall():
    found = count([beat(0), beat(10), beat(20), beat(30)], [beat(0), beat(10), beat(20)], 1)
    assert (found.matched, found.precision, found.recall) == (3, 3 / 4, 1.0)


def test_extra_observed_heartbeats_lower_recall_and_not_precision():
    observed = [beat(t) for t in (0, 10, 20, 30, 40)]
    found = count([beat(0), beat(10), beat(20)], observed, 1)
    assert (found.matched, found.precision, found.recall) == (3, 1.0, 3 / 5)


def test_a_time_exactly_the_tolerance_away_matches_and_a_hair_more_does_not():
    assert count([beat(0)], [beat(10)], 10).matched == 1
    assert count([beat(0)], [beat(10.001)], 10).matched == 0
    assert count([beat(10)], [beat(0)], 10).matched == 1  # either way round


def test_the_entity_and_the_type_must_both_be_the_same():
    assert count([beat(0)], [beat(0, "/b.py")], 5).matched == 0
    assert count([beat(0)], [beat(0, kind="app")], 5).matched == 0
    assert count([beat(0, "Claude s", "app")], [beat(0, "Claude s", "app")], 5).matched == 1


def test_a_heartbeat_is_used_once():
    # Two predicted heartbeats close to one observed one: only one pair.
    found = count([beat(0), beat(1)], [beat(0.5)], 5)
    assert (found.matched, found.precision, found.recall) == (1, 1 / 2, 1.0)


def test_pairing_the_earliest_two_that_fit_keeps_every_pair_a_nearest_first_rule_would_lose():
    # Predicted 0 and 10, observed 9 and 19, tolerance 10. Pairing 10 with 9 first (the nearest)
    # would leave 0 and 19 apart by 19. Taking the earliest that fit gives 0-9 and 10-19: two.
    assert count([beat(0), beat(10)], [beat(9), beat(19)], 10).matched == 2


def test_nothing_to_compare_has_no_precision_and_no_recall():
    empty = count([], [], 5)
    assert (empty.precision, empty.recall) == (None, None)
    only_predicted = count([beat(0)], [], 5)
    assert (only_predicted.precision, only_predicted.recall) == (0.0, None)
    only_observed = count([], [beat(0)], 5)
    assert (only_observed.precision, only_observed.recall) == (None, 0.0)


def brute_force(predicted, observed, tolerance):
    """The largest number of pairs, by trying every way: the oracle for the walk."""

    @cache
    def best(i, j):
        if i == len(predicted) or j == len(observed):
            return 0
        options = [best(i + 1, j), best(i, j + 1)]
        if abs(predicted[i] - observed[j]) <= tolerance:
            options.append(1 + best(i + 1, j + 1))
        return max(options)

    return best(0, 0)


TIMES = st.lists(st.integers(0, 40), max_size=7)
TOLERANCES = st.integers(0, 15)


@given(TIMES, TIMES, TOLERANCES)
def test_the_walk_finds_the_largest_pairing(predicted, observed, tolerance):
    found = count([beat(t) for t in predicted], [beat(t) for t in observed], tolerance)
    assert found.matched == brute_force(sorted(predicted), sorted(observed), tolerance)


@given(TIMES, TIMES, TOLERANCES)
def test_swapping_the_two_sides_gives_the_same_pairs(predicted, observed, tolerance):
    p, o = [beat(t) for t in predicted], [beat(t) for t in observed]
    assert count(p, o, tolerance).matched == count(o, p, tolerance).matched


@given(TIMES, TIMES, TOLERANCES, TOLERANCES)
def test_a_larger_tolerance_never_pairs_fewer(predicted, observed, low, high):
    low, high = sorted((low, high))
    p, o = [beat(t) for t in predicted], [beat(t) for t in observed]
    assert count(p, o, low).matched <= count(p, o, high).matched <= min(len(p), len(o))


@given(
    st.lists(st.tuples(st.integers(0, 40), st.sampled_from(["/a.py", "/b.py"])), max_size=8),
    st.lists(st.tuples(st.integers(0, 40), st.sampled_from(["/a.py", "/b.py"])), max_size=8),
)
def test_with_no_limit_on_the_distance_each_entity_pairs_its_smaller_side(predicted, observed):
    p = [beat(t, e) for t, e in predicted]
    o = [beat(t, e) for t, e in observed]
    expected = sum(
        min(sum(1 for _, e in predicted if e == name), sum(1 for _, e in observed if e == name))
        for name in ("/a.py", "/b.py")
    )
    assert count(p, o, 10**9).matched == expected


# --- the session key ----------------------------------------------------------------------


def test_the_session_key_counts_the_window_by_ai_session():
    key = SessionKey(window=5, same=3, other=1, none=1)
    assert (key.unattributed, key.unattributed_share, key.holds) == (2, 0.4, False)


@pytest.mark.parametrize(
    ("key", "holds"),
    [
        (SessionKey(4, 4, 0, 0), True),
        (SessionKey(4, 2, 0, 2), True),  # heartbeats with no session do not contradict it
        (SessionKey(4, 3, 1, 0), False),
        (SessionKey(4, 0, 4, 0), False),
        (SessionKey(4, 0, 0, 4), None),  # no heartbeat has a session: no evidence
        (SessionKey(0, 0, 0, 0), None),
    ],
)
def test_the_key_holds_when_every_session_that_is_there_is_the_runs(key, holds):
    assert key.holds is holds


def test_an_empty_window_has_no_unattributed_share():
    assert SessionKey(0, 0, 0, 0).unattributed_share is None


# --- the runs ---------------------------------------------------------------------------


def epoch(clock):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


def put(con, subject, rows):
    import_id = create_import(con, subject, "hackatime-export")
    insert_batch(con, import_id, subject, rows)


def row(clock, entity, category="ai coding", session=None):
    return heartbeat(time=epoch(clock), entity=entity, category=category, ai_session=session)


@pytest.fixture
def run_one(con):
    # Run 001 is 09:00 to 10:00 and its session id is `SESSION`.
    # Observed, in the window: O1 09:00:30 /a.py, O2 09:01:00 /a.py and O3 09:30:00 /b.py with the
    # run's session, O4 09:40:00 /c.py with another session, and O5 09:50:00 /h.py, a human
    # heartbeat (category coding) with no session. O5 is not compared, only counted and credited.
    # Predicted: P1 09:00:35 /a.py, P2 09:01:00 /a.py, P3 09:30:20 /b.py and P4 09:45:00 /d.py.
    save_runs(con, read_runs(RUNS).runs)
    put(
        con,
        "obs",
        [
            row("09:00:30", "/a.py", session=SESSION),
            row("09:01:00", "/a.py", session=SESSION),
            row("09:30:00", "/b.py", session=SESSION),
            row("09:40:00", "/c.py", session="another-session"),
            row("09:50:00", "/h.py", category="coding"),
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
        ],
    )
    return con


def validate(con, tolerance=10.0, engines=None):
    return validate_runs(con, "obs", "pred", engines, EngineParams(), tolerance)


def test_precision_and_recall_for_a_run_at_a_tolerance(run_one):
    # At 10 s: P1-O1 (5 s) and P2-O2 (0 s) pair, P3-O3 are 20 s apart and do not, P4 has no
    # observed counterpart and O4 no predicted one. Matched 2 of 4 predicted and 2 of 4 observed
    # (the human heartbeat is not compared).
    first = validate(run_one)[0]
    assert first.matching == Matching(predicted=4, observed=4, matched=2)
    assert (first.matching.precision, first.matching.recall) == (0.5, 0.5)
    assert first.tolerance_s == 10.0


def test_a_larger_tolerance_pairs_the_late_heartbeat(run_one):
    # At 30 s P3-O3 (20 s) pairs too: 3 of 4 on each side.
    first = validate(run_one, tolerance=30.0)[0]
    assert (first.matching.matched, first.matching.precision, first.matching.recall) == (
        3,
        0.75,
        0.75,
    )


def test_the_share_of_the_window_that_cannot_be_attributed_by_session(run_one):
    # Five heartbeats in the window: 3 with the run's session, 1 with another, 1 with none.
    key = validate(run_one)[0].session
    assert key == SessionKey(window=5, same=3, other=1, none=1)
    assert (key.unattributed_share, key.holds) == (0.4, False)


def test_the_credit_of_each_side_and_the_seconds_it_loses_by_cause(run_one):
    # Observed, all five heartbeats: gaps 30, 1,740, 600 and 600. Hackatime caps three of them at
    # 120: it credits 30 + 120 + 120 + 120 = 390 and loses (1,740 - 120) + 2 x (600 - 120) = 2,580
    # to `capped`. Predicted, four heartbeats: gaps 25, 1,760 and 880: 25 + 120 + 120 = 265, and
    # (1,760 - 120) + (880 - 120) = 2,400 lost to `capped`.
    first = validate(run_one)[0]
    seen, made = first.observed["hackatime"], first.predicted["hackatime"]
    assert (seen.heartbeats, seen.credited_s, seen.lost_s["capped"]) == (5, 390.0, 2580.0)
    assert (made.heartbeats, made.credited_s, made.lost_s["capped"]) == (4, 265.0, 2400.0)
    assert (seen.lost_s["joined"], seen.lost_s["first"]) == (0.0, 0.0)


def test_another_engine_loses_its_seconds_to_its_own_cause(run_one):
    # WakaTime (900 s) drops the 1,740 s gap and credits the rest: 30 + 600 + 600 = 1,230.
    first = validate(run_one, engines=["hackatime", "wakatime"])[0]
    seen = first.observed["wakatime"]
    assert (seen.credited_s, seen.lost_s["dropped"]) == (1230.0, 1740.0)
    assert set(first.observed) == {"hackatime", "wakatime"}


def test_runs_with_nothing_in_their_window_have_nothing_to_report(run_one):
    second = validate(run_one)[1]
    assert second.matching == Matching(0, 0, 0)
    assert (second.matching.precision, second.matching.recall) == (None, None)
    assert second.session == SessionKey(0, 0, 0, 0)
    assert second.observed["hackatime"].credited_s == 0.0


def test_a_run_with_no_end_event_has_no_session_to_check_but_its_window_is_compared(run_one):
    crashed = validate(run_one)[2]
    assert (crashed.run.open, crashed.session) == (True, None)
    assert (crashed.start, crashed.end) == (epoch("12:00:00"), epoch("14:00:00"))


def test_every_saved_run_is_in_the_report_oldest_first(run_one):
    assert [v.run.task for v in validate(run_one)] == [
        "001-first",
        "002-second",
        "003-crashed",
        "004-fourth",
    ]


@pytest.mark.parametrize("tolerance", [0, -1.0, float("nan")])
def test_a_tolerance_that_is_not_positive_is_refused(run_one, tolerance):
    with pytest.raises(ValueError, match="positive number of seconds"):
        validate(run_one, tolerance=tolerance)


def test_an_unknown_subject_or_engine_is_refused(run_one):
    with pytest.raises(ValueError, match="no heartbeats for subject 'nobody'"):
        validate_runs(run_one, "nobody", "pred", None, EngineParams())
    with pytest.raises(ValueError, match="unknown engine 'nope'"):
        validate(run_one, engines=["nope"])
