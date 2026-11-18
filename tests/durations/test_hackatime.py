"""The Hackatime engine, R1: hand-computed goldens, then Hypothesis against the spec."""

import pytest
from hypothesis import given

from durations.spec import BARE, credit_rows, grouped_rows, spec_credits, spec_grouped_credits
from factories import EPOCH, TIMEOUTS, dyadic_times, heartbeat, heartbeat_lists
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


def test_a_row_is_about_the_later_heartbeat_which_also_owns_the_credit(load, shared):
    seqs, credits = credit(load, shared, [0, 10, 25])
    rows = credits.order("time").project("seq, owner_seq, prev_seq").fetchall()
    assert rows == [
        (seqs[0], seqs[0], None),
        (seqs[1], seqs[1], seqs[0]),
        (seqs[2], seqs[2], seqs[1]),
    ]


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


def in_projects(*points):
    """Heartbeats from (project, offset) pairs, each with its own entity."""
    return [
        heartbeat(time=EPOCH + offset, entity=f"/f{n}.py", project=project)
        for n, (project, offset) in enumerate(points)
    ]


def grouped(load, shared, points, **params):
    seqs = load(in_projects(*points))
    return seqs, ENGINE.credits(shared, "heartbeats", EngineParams(**params))


def test_a_grouped_table_leads_with_the_group_columns(load, shared):
    _, credits = grouped(load, shared, [("a", 0), ("a", 5)], group_by=("project", "language"))
    assert tuple(credits.columns) == ("project", "language", *CREDIT_COLUMNS)


def test_a_gap_across_groups_is_credited_to_nobody(load, shared):
    # a at 0, b at 100, a at 200. Group a has the gap 0 to 200, capped at 120. Group b has one
    # heartbeat and earns 0. The gaps 0 to 100 and 100 to 200 belong to neither, so the groups sum
    # to 120 where the ungrouped total is 100 + 100 = 200: 80 s are lost.
    s, credits = grouped(load, shared, [("a", 0), ("b", 100), ("a", 200)], group_by=("project",))
    assert grouped_rows(credits, "project") == [
        ("a", s[0], None, None, 0.0, "first"),
        ("b", s[1], None, None, 0.0, "first"),
        ("a", s[2], s[0], 200.0, 120.0, "capped"),
    ]
    assert total(credits) == 120.0
    assert total(ENGINE.credits(shared, "heartbeats", EngineParams())) == 200.0


def test_interleaved_groups_can_sum_to_more_than_the_ungrouped_total(load, shared):
    # a at 0, 20, 40 and b at 10, 30. Ungrouped: four gaps of 10, total 40. Group a: 20 + 20 = 40.
    # Group b: 20. The groups sum to 60 because each counts the time the other one spans.
    points = [("a", 0), ("b", 10), ("a", 20), ("b", 30), ("a", 40)]
    s, credits = grouped(load, shared, points, group_by=("project",))
    assert grouped_rows(credits, "project") == [
        ("a", s[0], None, None, 0.0, "first"),
        ("b", s[1], None, None, 0.0, "first"),
        ("a", s[2], s[0], 20.0, 20.0, "joined"),
        ("b", s[3], s[1], 20.0, 20.0, "joined"),
        ("a", s[4], s[2], 20.0, 20.0, "joined"),
    ]
    assert total(credits) == 60.0
    assert total(ENGINE.credits(shared, "heartbeats", EngineParams())) == 40.0


def test_a_null_group_value_is_a_group_of_its_own(load, shared):
    # No project at 0 and 10 (gap 10), project a at 5 (alone, earns 0). Total 10.
    s, credits = grouped(load, shared, [(None, 0), ("a", 5), (None, 10)], group_by=("project",))
    assert grouped_rows(credits, "project") == [
        (None, s[0], None, None, 0.0, "first"),
        ("a", s[1], None, None, 0.0, "first"),
        (None, s[2], s[0], 10.0, 10.0, "joined"),
    ]


def test_two_group_columns_partition_by_the_pair(load, shared):
    # Python and Go in project a at 0, 10, 30. By (project, language) the Python rows 0 and 30
    # form one chain with a gap of 30, the Go row is alone: total 30.
    seqs = load(
        [
            heartbeat(time=EPOCH, entity="/x.py", language="Python"),
            heartbeat(time=EPOCH + 10, entity="/y.go", language="Go"),
            heartbeat(time=EPOCH + 30, entity="/z.py", language="Python"),
        ]
    )
    credits = ENGINE.credits(shared, "heartbeats", EngineParams(group_by=("project", "language")))
    assert grouped_rows(credits, "project", "language") == [
        ("demo", "Python", seqs[0], None, None, 0.0, "first"),
        ("demo", "Go", seqs[1], None, None, 0.0, "first"),
        ("demo", "Python", seqs[2], seqs[0], 30.0, 30.0, "joined"),
    ]


def test_the_coding_scope_drops_other_categories_before_gaps_are_measured(load, shared):
    # coding at 0, debugging at 100, coding at 200. All: 100 + 100 = 200. Coding only: the two
    # coding rows are 200 apart, capped at 120.
    load(
        [
            heartbeat(time=EPOCH, entity="/a", category="coding"),
            heartbeat(time=EPOCH + 100, entity="/b", category="debugging"),
            heartbeat(time=EPOCH + 200, entity="/c", category="coding"),
        ]
    )
    scoped = ENGINE.credits(shared, "heartbeats", EngineParams(scope="coding_only"))
    assert total(scoped) == 120.0
    assert total(ENGINE.credits(shared, "heartbeats", EngineParams())) == 200.0


def test_the_valid_timestamp_scope_drops_times_outside_the_server_range(load_bare, shared):
    # Times -10, 0, 10 and 253,402,300,800 (one second past the last valid one). Only 0 and 10
    # are kept: credit 10.
    rows = in_projects(("a", 0), ("a", 0), ("a", 10), ("a", 0))
    times = [-10.0, 0.0, 10.0, 253_402_300_800.0]
    load_bare(
        [row.model_copy(update={"time": time}) for row, time in zip(rows, times, strict=True)]
    )
    scoped = ENGINE.credits(shared, BARE, EngineParams(scope="with_valid_timestamps"))
    assert total(scoped) == 10.0
    assert scoped.count("owner_seq").fetchall() == [(2,)]


def test_the_server_time_range_applies_without_asking(load_bare, shared):
    # `duration_seconds` begins with `with_valid_timestamps`, so this engine drops times outside
    # [0, 253,402,300,799] under every scope. Times -10, 0, 10 and 253,402,300,800 leave 0 and 10:
    # credit 10. Without the filter the gaps would be 10, 10 and a capped 120: 140.
    rows = in_projects(("a", 0), ("a", 0), ("a", 10), ("a", 0))
    times = [-10.0, 0.0, 10.0, 253_402_300_800.0]
    load_bare(
        [row.model_copy(update={"time": time}) for row, time in zip(rows, times, strict=True)]
    )
    credits = ENGINE.credits(shared, BARE, EngineParams())
    assert total(credits) == 10.0
    assert credits.count("owner_seq").fetchall() == [(2,)]


def bare_total(shared):
    return total(ENGINE.credits(shared, BARE, EngineParams()))


@given(rows=heartbeat_lists(), timeout=TIMEOUTS)
def test_credit_table_equals_the_spec(load_bare, shared, rows, timeout):
    load_bare(rows)
    credits = ENGINE.credits(shared, BARE, EngineParams(timeout_s=timeout))
    expected = spec_credits(shared.execute(f"SELECT seq, time FROM {BARE}").fetchall(), timeout)
    assert credit_rows(credits) == expected
    assert total(credits) == sum(row[3] for row in expected)


PROJECTS = ("a", "b", "c", None)


@given(rows=heartbeat_lists(projects=PROJECTS), timeout=TIMEOUTS)
def test_grouped_credit_table_equals_the_spec_per_group(load_bare, shared, rows, timeout):
    load_bare(rows)
    params = EngineParams(timeout_s=timeout, group_by=("project",))
    credits = ENGINE.credits(shared, BARE, params)
    stored = shared.execute(f"SELECT seq, time, project FROM {BARE}").fetchall()
    assert grouped_rows(credits, "project") == spec_grouped_credits(stored, timeout)


@given(rows=heartbeat_lists(projects=("only",)), timeout=TIMEOUTS)
def test_with_one_group_the_grouped_table_is_the_ungrouped_one(load_bare, shared, rows, timeout):
    load_bare(rows)
    ungrouped = ENGINE.credits(shared, BARE, EngineParams(timeout_s=timeout))
    one_group = ENGINE.credits(shared, BARE, EngineParams(timeout_s=timeout, group_by=("project",)))
    assert credit_rows(one_group) == credit_rows(ungrouped)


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
