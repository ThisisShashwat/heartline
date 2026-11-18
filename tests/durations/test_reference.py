"""The Hackatime engine held to the queries copied from Hackatime's source (durations/reference/).

The reference files are plain Postgres SQL and DuckDB runs them unchanged. Over the same heartbeats
they must give the same totals as the engine, to the last bit.
"""

import math
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from durations.reference import reference_rows, reference_total, upstream_day_expression
from durations.spec import BARE
from factories import (
    EPOCH,
    KOLKATA,
    KOLKATA_MIDNIGHT,
    TICK,
    TIMEOUTS,
    ZONES,
    heartbeat,
    heartbeat_lists,
)
from heartline.durations.base import EngineParams
from heartline.durations.by_day import DAY_SECONDS, ByDay, durations_by_day
from heartline.durations.hackatime import Hackatime
from heartline.durations.scoped import double

ENGINE = Hackatime()
UNGROUPED = "hackatime_ungrouped.sql"
GROUPED = "hackatime_grouped.sql"
WITH_ID = "reference_heartbeats"
PROJECTS = ("a", "b", "c", None)


@pytest.fixture(scope="module")
def with_id(shared, load_bare):
    """`BARE` with `seq` as `id`, the column the upstream queries order by."""
    shared.execute(
        f"CREATE VIEW {WITH_ID} AS "
        f"SELECT seq AS id, 1 AS user_id, time, project, category FROM {BARE}"
    )


def engine_total(shared, timeout=None):
    credits = ENGINE.credits(shared, BARE, EngineParams(timeout_s=timeout))
    return credits.aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]


def upstream_total(shared, timeout=120.0):
    return reference_total(shared, UNGROUPED, WITH_ID, timeout)


def engine_groups(shared, timeout=None, group_by=("project",), tz="UTC"):
    """Each group's credited seconds from the engine, keyed by the group value."""
    params = EngineParams(timeout_s=timeout, group_by=group_by, tz=tz)
    credits = ENGINE.credits(shared, BARE, params)
    keys = ", ".join(f'"{column}"' for column in group_by)
    rows = credits.aggregate(f"{keys}, coalesce(sum(credit_s), 0)", keys).fetchall()
    return {row[0]: row[1] for row in rows}


def upstream_groups(shared, group_expr='"project"', timeout=120.0):
    """The same from the upstream grouped query: `grouped_time` and its sum, as a dict."""
    return dict(reference_rows(shared, GROUPED, WITH_ID, timeout, group_expr=group_expr))


def load_at(load_bare, times, projects=None):
    """Heartbeats at exactly `times`, which may lie outside the model's accepted band."""
    projects = projects or ["demo"] * len(times)
    load_bare(
        [
            heartbeat(project=project).model_copy(update={"time": time})
            for time, project in zip(times, projects, strict=True)
        ]
    )


def test_a_working_day_totals_the_same(load_bare, shared, with_id):
    # Gaps 30, 30, 40, 300, 20, 29,580. Credits 30 + 30 + 40 + 120 + 20 + 120 = 360, in both.
    offsets = [0, 30, 60, 100, 400, 420, 30_000]
    load_at(load_bare, [EPOCH + offset for offset in offsets])
    assert upstream_total(shared) == 360.0
    assert engine_total(shared) == 360.0


def test_no_heartbeats_total_zero_in_both(load_bare, shared, with_id):
    load_at(load_bare, [])
    assert upstream_total(shared) == 0.0
    assert engine_total(shared) == 0.0


def test_the_query_also_drops_times_outside_the_server_range(load_bare, shared, with_id):
    # Times -10, 0, 10 and 253,402,300,800 leave 0 and 10, so both give 10. The port once credited
    # 140 here (10 + 10 + a capped 120), because it applied the range only under the
    # `with_valid_timestamps` scope and the query applies it under every scope (T014a).
    load_at(load_bare, [-10.0, 0.0, 10.0, 253_402_300_800.0])
    assert upstream_total(shared) == 10.0
    assert engine_total(shared) == 10.0


@given(rows=heartbeat_lists(), timeout=TIMEOUTS)
def test_every_generated_input_totals_the_same(load_bare, shared, with_id, rows, timeout):
    load_bare(rows)
    assert engine_total(shared, timeout) == upstream_total(shared, timeout)


def test_groups_lose_the_gap_between_them_in_both(load_bare, shared, with_id):
    # a at 0, b at 100, a at 200: group a's gap 0 to 200 is capped at 120, group b has one
    # heartbeat and earns 0. The gaps between the groups belong to nobody.
    load_at(load_bare, [EPOCH, EPOCH + 100, EPOCH + 200], ["a", "b", "a"])
    assert upstream_groups(shared) == {"a": 120.0, "b": 0.0}
    assert engine_groups(shared) == {"a": 120.0, "b": 0.0}


def test_a_null_group_is_a_group_in_both(load_bare, shared, with_id):
    # No project at 0 and 10, project a at 5. NULL partitions and groups together, so the NULL
    # group earns 10 and a earns 0. This settles the T016 assumption from the upstream query.
    load_at(load_bare, [EPOCH, EPOCH + 5, EPOCH + 10], [None, "a", None])
    assert upstream_groups(shared) == {None: 10.0, "a": 0.0}
    assert engine_groups(shared) == {None: 10.0, "a": 0.0}


def test_a_group_can_span_the_heartbeats_of_another_in_both(load_bare, shared, with_id):
    # a at 0, 20, 40 and b at 10, 30: a earns 20 + 20 and b 20, which is 60 against 40 ungrouped.
    times = [EPOCH + offset for offset in (0, 10, 20, 30, 40)]
    load_at(load_bare, times, ["a", "b", "a", "b", "a"])
    assert upstream_groups(shared) == {"a": 40.0, "b": 20.0}
    assert engine_groups(shared) == {"a": 40.0, "b": 20.0}


@given(rows=heartbeat_lists(projects=PROJECTS), timeout=TIMEOUTS)
def test_every_generated_grouping_totals_the_same(load_bare, shared, with_id, rows, timeout):
    load_bare(rows)
    assert engine_groups(shared, timeout) == upstream_groups(shared, timeout=timeout)


BY_DAY = "hackatime_by_day.sql"
CATEGORIES = {"ai": "ai coding", "human": "coding", "none": None}


def upstream_by_day(shared, start, end, timeout=120.0):
    """The query's row for the one user, trimmed to the range's days as the Ruby does."""
    fill = {"range_begin": double(start), "range_end": double(end)}
    rows = reference_rows(shared, BY_DAY, WITH_ID, timeout, **fill)
    days = math.ceil((end - start) / DAY_SECONDS)
    if not rows:  # no heartbeat in range: no row, where the port gives zeros
        return ByDay(0.0, (0.0,) * days)
    _, other, *ai = rows[0]
    return ByDay(other, tuple(ai[:days]))


def test_the_slices_and_the_ai_split_are_the_same_in_both(load_bare, shared, with_id):
    # The golden of test_by_day.py: AI by day (70, 120, 220) and other 80, over three days.
    points = [(0, "coding"), (30, "coding"), (100, "ai coding"), (86_410, "ai coding")]
    points += [(86_460, "coding"), (172_805, "ai coding"), (172_905, "ai coding")]
    load_bare(
        [
            heartbeat(category=category).model_copy(update={"time": EPOCH + offset})
            for offset, category in points
        ]
    )
    end = EPOCH + 3 * DAY_SECONDS
    expected = ByDay(80.0, (70.0, 120.0, 220.0))
    assert upstream_by_day(shared, EPOCH, end) == expected
    assert durations_by_day(shared, BARE, EPOCH, end) == expected


@given(
    rows=heartbeat_lists(projects=tuple(CATEGORIES)),
    back=st.integers(0, 2 * DAY_SECONDS * TICK),
    span=st.integers(0, 7 * DAY_SECONDS * TICK).map(lambda ticks: ticks / TICK),
    timeout=TIMEOUTS,
)
def test_every_generated_range_gives_the_same_days(
    load_bare, shared, with_id, rows, back, span, timeout
):
    rows = [row.model_copy(update={"category": CATEGORIES[row.project]}) for row in rows]
    load_bare(rows)
    start = min((row.time for row in rows), default=EPOCH) - back / TICK
    end = start + span
    assert durations_by_day(shared, BARE, start, end, timeout) == upstream_by_day(
        shared, start, end, timeout
    )


@given(
    points=st.lists(
        st.tuples(
            st.integers(0, 6),
            st.sampled_from([-1 / TICK, 0.0, 1 / TICK, 0.5, 1.0]),
            st.sampled_from(list(CATEGORIES.values())),
        ),
        max_size=14,
    ),
    days=st.integers(1, 7),
)
def test_heartbeats_at_slice_boundaries_give_the_same_days(
    load_bare, shared, with_id, points, days
):
    # Times at whole days from the start of the range, plus or minus a tick: random times almost
    # never land on a slice boundary, which is where a wrong slice length would show.
    load_bare(
        [
            heartbeat(category=category).model_copy(
                update={"time": EPOCH + day * DAY_SECONDS + delta}
            )
            for day, delta, category in points
        ]
    )
    end = EPOCH + days * DAY_SECONDS
    assert durations_by_day(shared, BARE, EPOCH, end) == upstream_by_day(shared, EPOCH, end)


def engine_days(shared, timeout, zone):
    return engine_groups(shared, timeout, group_by=("day",), tz=zone)


def upstream_days(shared, timeout, zone):
    """`daily_durations`' groups: its day is a timestamp at local midnight, so keep the date."""
    groups = upstream_groups(shared, upstream_day_expression(zone), timeout)
    return {day.date(): total for day, total in groups.items()}


def test_the_day_expression_is_read_from_the_vendored_ruby():
    assert upstream_day_expression(KOLKATA) == (
        "DATE_TRUNC('day', to_timestamp(time) AT TIME ZONE 'Asia/Kolkata')"
    )


def test_a_gap_across_local_midnight_is_lost_in_both(load_bare, shared, with_id):
    # Kolkata midnight is 1,699,986,600. Heartbeats at -60, -30, +30 and +90 s from it: the days
    # earn 30 and 60 and the 60 s gap across midnight belongs to neither.
    load_at(load_bare, [KOLKATA_MIDNIGHT + at for at in (-60, -30, 30, 90)])
    expected = {date(2023, 11, 14): 30.0, date(2023, 11, 15): 60.0}
    assert upstream_days(shared, 120.0, KOLKATA) == expected
    assert engine_days(shared, 120.0, KOLKATA) == expected


@given(
    rows=heartbeat_lists(),
    timeout=TIMEOUTS,
    zone=st.sampled_from(ZONES),
    shift=st.integers(-250 * 86_400, 100 * 86_400),
)
def test_every_generated_day_grouping_totals_the_same(
    load_bare, shared, with_id, rows, timeout, zone, shift
):
    load_bare([row.model_copy(update={"time": row.time + shift}) for row in rows])
    assert engine_days(shared, timeout, zone) == upstream_days(shared, timeout, zone)


# --- The `no_ai_coding` filter -------------------------------------------------------------------

WITHOUT_AI = "reference_without_ai_coding"
CATEGORY_OF_PROJECT = {"a": "coding", "ai": "ai coding", "b": None}


@pytest.fixture(scope="module")
def without_ai(shared, with_id):
    """The relation `stats_controller.rb` builds, `where.not(category: "ai coding")`, which Rails
    writes as `!=` (so a NULL category goes too) and `duration_seconds` then reads."""
    shared.execute(
        f"CREATE VIEW {WITHOUT_AI} AS SELECT * FROM {WITH_ID} WHERE category != 'ai coding'"
    )


@given(rows=heartbeat_lists(projects=tuple(CATEGORY_OF_PROJECT)), timeout=TIMEOUTS)
def test_every_generated_no_ai_coding_total_is_the_same(
    load_bare, shared, with_id, without_ai, rows, timeout
):
    rows = [row.model_copy(update={"category": CATEGORY_OF_PROJECT[row.project]}) for row in rows]
    load_bare(rows)
    credits = ENGINE.credits(shared, BARE, EngineParams(timeout_s=timeout, scope="no_ai_coding"))
    engine = credits.aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]
    assert engine == reference_total(shared, UNGROUPED, WITHOUT_AI, timeout)
