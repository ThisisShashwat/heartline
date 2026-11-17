"""The WakaTime engine: the FAQ example, the boundary assumption and a spec to hold it to."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from durations.spec import (
    BARE,
    credit_rows,
    grouped_rows,
    spec_wakatime_credits,
)
from factories import EPOCH, TICK, heartbeat, heartbeat_lists
from heartline.durations.base import CREDIT_COLUMNS, EngineParams
from heartline.durations.hackatime import Hackatime
from heartline.durations.wakatime import BOUNDARY, WakaTime

ENGINE = WakaTime()
MINUTE = 60


def at(*offsets):
    return [heartbeat(time=EPOCH + offset, entity=f"/f{n}.py") for n, offset in enumerate(offsets)]


def total(credits):
    return credits.aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]


# WakaTime's FAQ: two minutes of typing, a 13 minute break, then one more minute of typing. The
# heartbeats are at 0 and 2 minutes, then 15 and 16 minutes.
FAQ = (0, 2 * MINUTE, 15 * MINUTE, 16 * MINUTE)


@pytest.mark.parametrize(
    ("timeout_minutes", "credited_minutes"), [(10, 3), (15, 16), (30, 16)], ids=lambda n: f"{n}min"
)
def test_the_faq_example(load, shared, timeout_minutes, credited_minutes):
    # Gaps are 2, 13 and 1 minutes. At 10 minutes the 13 minute gap is dropped: 2 + 1 = 3. At 15 and
    # at 30 minutes it joins: 2 + 13 + 1 = 16.
    load(at(*FAQ))
    params = EngineParams(timeout_s=timeout_minutes * MINUTE)
    credits = ENGINE.credits(shared, "heartbeats", params)
    assert total(credits) == credited_minutes * MINUTE


def test_a_dropped_gap_is_marked_and_earns_nothing(load, shared):
    s = load(at(*FAQ))
    credits = ENGINE.credits(shared, "heartbeats", EngineParams(timeout_s=10 * MINUTE))
    assert credit_rows(credits) == [
        (s[0], None, None, 0.0, "first"),
        (s[1], s[0], 120.0, 120.0, "joined"),
        (s[2], s[1], 780.0, 0.0, "dropped"),
        (s[3], s[2], 60.0, 60.0, "joined"),
    ]


def test_the_columns_are_the_contract(load, shared):
    load(at(0, 10))
    credits = ENGINE.credits(shared, "heartbeats", EngineParams())
    assert tuple(credits.columns) == CREDIT_COLUMNS


def test_the_default_timeout_is_fifteen_minutes():
    assert ENGINE.default_timeout_s == 900.0


def test_a_gap_of_exactly_the_timeout_counts_by_assumption(load, shared):
    # The documentation does not say which side an equal gap is on. BOUNDARY assumes "within"
    # includes it: 900 s earns 900. If BOUNDARY changes to "<", this test is the one to change.
    assert BOUNDARY == "<="
    s = load(at(0, 900))
    assert credit_rows(ENGINE.credits(shared, "heartbeats", EngineParams()))[1] == (
        s[1],
        s[0],
        900.0,
        900.0,
        "joined",
    )


def test_a_gap_just_over_the_timeout_earns_nothing(load, shared):
    s = load(at(0, 900.5))
    row = credit_rows(ENGINE.credits(shared, "heartbeats", EngineParams()))[1]
    assert row == (s[1], s[0], 900.5, 0.0, "dropped")


def test_it_disagrees_with_hackatime_on_a_long_gap(load, shared):
    # One 780 s gap. WakaTime at 900 s earns all 780. Hackatime caps at 120 s and earns 120.
    load(at(0, 780))
    waka = total(ENGINE.credits(shared, "heartbeats", EngineParams()))
    hackatime = total(Hackatime().credits(shared, "heartbeats", EngineParams()))
    assert (waka, hackatime) == (780.0, 120.0)


def test_with_groups_gaps_are_measured_inside_each_group(load, shared):
    # a at 0 and 200, b at 100. Group a has the gap 200, within 900: earns 200. b is alone.
    s = load(
        [
            heartbeat(time=EPOCH, entity="/a", project="a"),
            heartbeat(time=EPOCH + 100, entity="/b", project="b"),
            heartbeat(time=EPOCH + 200, entity="/c", project="a"),
        ]
    )
    credits = ENGINE.credits(shared, "heartbeats", EngineParams(group_by=("project",)))
    assert grouped_rows(credits, "project") == [
        ("a", s[0], None, None, 0.0, "first"),
        ("b", s[1], None, None, 0.0, "first"),
        ("a", s[2], s[0], 200.0, 200.0, "joined"),
    ]


def test_it_says_it_is_not_verified_against_the_server():
    assert ENGINE.fidelity == "documented"
    assert "Not verified against the server" in ENGINE.description


TIMEOUTS = st.sampled_from([1 / TICK, 0.5, 60.0, 120.0, 600.0, 900.0])


@given(rows=heartbeat_lists(), timeout=TIMEOUTS)
def test_credit_table_equals_the_spec(load_bare, shared, rows, timeout):
    load_bare(rows)
    credits = ENGINE.credits(shared, BARE, EngineParams(timeout_s=timeout))
    stored = shared.execute(f"SELECT seq, time FROM {BARE}").fetchall()
    assert credit_rows(credits) == spec_wakatime_credits(stored, timeout)
