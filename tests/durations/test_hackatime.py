"""The Hackatime engine, R1: hand-computed goldens, then Hypothesis against the spec."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from durations.spec import BARE, credit_rows, spec_credits
from factories import EPOCH, TICK, dyadic_times, heartbeat, heartbeat_lists
from heartline.durations.base import CREDIT_COLUMNS, EngineParams
from heartline.durations.hackatime import Hackatime

ENGINE = Hackatime()


def beats(*offsets):
    """Heartbeats `offsets` seconds after EPOCH, each with its own entity so none dedupes."""
    return [heartbeat(time=EPOCH + offset, entity=f"/f{n}.py") for n, offset in enumerate(offsets)]


def credit(load, shared, offsets, **params):
    """Load heartbeats at `offsets`, return their `seq` values and the credit table."""
    seqs = load(beats(*offsets))
    return seqs, ENGINE.credits(shared, "heartbeats", EngineParams(**params))


def total(credits):
    return credits.aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]


def test_columns_are_the_contract(load, shared):
    _, credits = credit(load, shared, [0, 10])
    assert tuple(credits.columns) == CREDIT_COLUMNS


def test_no_heartbeats_gives_an_empty_table(load, shared):
    _, credits = credit(load, shared, [])
    assert credit_rows(credits) == []
    assert total(credits) == 0


def test_one_heartbeat_credits_nothing(load, shared):
    seqs, credits = credit(load, shared, [0])
    assert credit_rows(credits) == [(seqs[0], None, None, 0.0, "first")]


def test_gaps_below_the_timeout_are_credited_whole(load, shared):
    # Gaps 10 and 25, both under 120 s: credit 10 + 25 = 35.
    s, credits = credit(load, shared, [0, 10, 35])
    assert credit_rows(credits) == [
        (s[0], None, None, 0.0, "first"),
        (s[1], s[0], 10.0, 10.0, "joined"),
        (s[2], s[1], 25.0, 25.0, "joined"),
    ]
    assert total(credits) == 35.0


def test_ties_have_zero_gaps_and_follow_seq(load, shared):
    # Offsets 0, 10, 10, 25 in insertion order. Sorted by (time, seq) the tie keeps insertion
    # order: gaps 10, 0, 15, credits 10 + 0 + 15 = 25. The third row's previous one is the second.
    s, credits = credit(load, shared, [0, 10, 10, 25])
    assert credit_rows(credits) == [
        (s[0], None, None, 0.0, "first"),
        (s[1], s[0], 10.0, 10.0, "joined"),
        (s[2], s[1], 0.0, 0.0, "joined"),
        (s[3], s[2], 15.0, 15.0, "joined"),
    ]
    assert total(credits) == 25.0


def test_ties_follow_seq_and_not_storage_order(load_bare, shared):
    # Offsets 5, 5, 5 get seq 1, 2, 3 but are stored as 3, 2, 1. Ordered by (time, seq) the chain
    # is 1, 2, 3: every gap is 0 and credits 0.
    s = load_bare(beats(5, 5, 5))
    credits = ENGINE.credits(shared, BARE, EngineParams())
    assert credit_rows(credits) == [
        (s[0], None, None, 0.0, "first"),
        (s[1], s[0], 0.0, 0.0, "joined"),
        (s[2], s[1], 0.0, 0.0, "joined"),
    ]


def test_input_order_does_not_decide_the_sequence(load, shared):
    # The same heartbeats inserted in the order 25, 0, 10: still sorted by time, credits 10 + 15.
    s, credits = credit(load, shared, [25, 0, 10])
    assert credit_rows(credits) == [
        (s[1], None, None, 0.0, "first"),
        (s[2], s[1], 10.0, 10.0, "joined"),
        (s[0], s[2], 15.0, 15.0, "joined"),
    ]


def test_a_gap_of_exactly_the_timeout_is_joined(load, shared):
    # 120 s is not above the timeout, so it is `joined`. LEAST(120, 120) gives 120 either way.
    s, credits = credit(load, shared, [0, 120])
    assert credit_rows(credits)[1] == (s[1], s[0], 120.0, 120.0, "joined")


def test_a_gap_just_above_the_timeout_is_capped(load, shared):
    # 120.001 s earns 120 s: the cap. The gap itself is the float difference of the two times.
    s, credits = credit(load, shared, [0, 120.001])
    owner, prev, gap, earned, outcome = credit_rows(credits)[1]
    assert (owner, prev, earned, outcome) == (s[1], s[0], 120.0, "capped")
    assert gap == pytest.approx(120.001, abs=1e-6)


def test_a_three_hour_gap_still_earns_two_minutes(load, shared):
    # 10,800 s gap earns 120 s, so 10,680 s are lost. Then a 30 s gap earns 30: total 150.
    s, credits = credit(load, shared, [0, 10_800, 10_830])
    assert credit_rows(credits)[1:] == [
        (s[1], s[0], 10_800.0, 120.0, "capped"),
        (s[2], s[1], 30.0, 30.0, "joined"),
    ]
    assert total(credits) == 150.0


def test_a_working_day(load, shared):
    # Gaps 30, 30, 40, 300, 20, 29,580. Credits 30 + 30 + 40 + 120 + 20 + 120 = 360.
    _, credits = credit(load, shared, [0, 30, 60, 100, 400, 420, 30_000])
    assert total(credits) == 360.0


def test_the_timeout_can_be_changed(load, shared):
    # Gaps 600 and 1,000 at 900 s: 600 is joined whole, 1,000 is capped at 900. Total 1,500.
    s, credits = credit(load, shared, [0, 600, 1_600], timeout_s=900)
    assert credit_rows(credits)[1:] == [
        (s[1], s[0], 600.0, 600.0, "joined"),
        (s[2], s[1], 1_000.0, 900.0, "capped"),
    ]
    assert total(credits) == 1_500.0


def test_a_window_narrows_before_gaps_are_measured(load, shared):
    # Offsets 0, 50, 100, 400 in [50, 400): 0 is out (before the start) and 400 is out (the end is
    # exclusive). 50 becomes the first heartbeat and earns 0, 100 earns 50: total 50.
    s, credits = credit(load, shared, [0, 50, 100, 400], window=(EPOCH + 50, EPOCH + 400))
    assert credit_rows(credits) == [
        (s[1], None, None, 0.0, "first"),
        (s[2], s[1], 50.0, 50.0, "joined"),
    ]


def test_a_window_with_no_heartbeats_is_empty(load, shared):
    _, credits = credit(load, shared, [0, 50], window=(EPOCH + 100, EPOCH + 200))
    assert credit_rows(credits) == []


def test_default_timeout_is_two_minutes():
    assert ENGINE.default_timeout_s == 120.0


def test_grouping_is_refused_until_r2(load, shared):
    load(beats(0, 10))
    with pytest.raises(ValueError, match="group"):
        ENGINE.credits(shared, "heartbeats", EngineParams(group_by=("project",)))


# Timeouts that are multiples of 1/1024 s keep every sum exact, so the comparisons below use `==`.
TIMEOUTS = st.sampled_from([1 / TICK, 0.5, 60.0, 120.0, 600.0, 900.0])


def bare_total(shared):
    return total(ENGINE.credits(shared, BARE, EngineParams()))


@given(rows=heartbeat_lists(), timeout=TIMEOUTS)
def test_credit_table_equals_the_spec(load_bare, shared, rows, timeout):
    load_bare(rows)
    credits = ENGINE.credits(shared, BARE, EngineParams(timeout_s=timeout))
    expected = spec_credits(shared.execute(f"SELECT seq, time FROM {BARE}").fetchall(), timeout)
    assert credit_rows(credits) == expected
    assert total(credits) == sum(row[3] for row in expected)


@given(rows=heartbeat_lists())
def test_total_ignores_input_order_and_the_seq_of_ties(load_bare, shared, rows):
    load_bare(rows)
    before = bare_total(shared)
    load_bare(list(reversed(rows)))
    assert bare_total(shared) == before


@given(rows=heartbeat_lists(), shift=dyadic_times(86_400))
def test_total_ignores_a_constant_shift_of_every_time(load_bare, shared, rows, shift):
    load_bare(rows)
    before = bare_total(shared)
    load_bare([row.model_copy(update={"time": row.time + (shift - EPOCH)}) for row in rows])
    assert bare_total(shared) == before


@given(rows=heartbeat_lists(), timeout=TIMEOUTS)
def test_every_heartbeat_has_a_row_and_none_credits_more_than_the_timeout(
    load_bare, shared, rows, timeout
):
    load_bare(rows)
    credits = ENGINE.credits(shared, BARE, EngineParams(timeout_s=timeout))
    assert credits.count("owner_seq").fetchall()[0][0] == len(rows)
    outside = credits.filter(f"credit_s > {timeout} OR credit_s < 0")
    assert outside.count("*").fetchall()[0][0] == 0
