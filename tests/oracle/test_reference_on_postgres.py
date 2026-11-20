"""Layer 5 of architecture.md section 7.3: Hackatime's own queries on a real Postgres.

The reference files in `durations/reference/` are the upstream SQL with only its parameters filled
in. Everywhere else the suite runs them on DuckDB, which leaves one question open: does Postgres,
the database Hackatime runs on, give the same numbers? Here the same text runs on Postgres over the
same heartbeats, and the result must equal what the DuckDB engine credits, to the last bit.

Only the parameters differ between the two runs: Postgres has no `DOUBLE`, so a number is written
`CAST('x' AS float8)` here. The tests skip without `HEARTLINE_PG_DSN` (see conftest.py).
"""

import math
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from budget import examples
from durations.reference import (
    engine_groups,
    engine_total,
    reference_rows,
    reference_sql,
    upstream_day_expression,
)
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
from heartline.durations.by_day import DAY_SECONDS, ByDay, durations_by_day

UNGROUPED = "hackatime_ungrouped.sql"
GROUPED = "hackatime_grouped.sql"
BY_DAY = "hackatime_by_day.sql"
ATTRIBUTED = "hackatime_attributed.sql"
WITH_ID = "reference_heartbeats"
PROJECTS = ("a", "b", "c", None)
CATEGORIES = {"ai": "ai coding", "human": "coding", "none": None}
EXAMPLES = examples(60)
RELATION = "oracle_heartbeats"  # the temporary table conftest.py makes


def number(value: float) -> str:
    """A float8 literal for `value`; parsing the repr is exact."""
    return f"CAST('{value!r}' AS float8)"


def on_postgres(pg, name: str, timeout: float = 120.0, **fill: str) -> list[tuple]:
    """The rows an upstream query gives on Postgres, over what `load_pg` stored."""
    return pg.execute(
        reference_sql(name, relation=RELATION, timeout=number(timeout), **fill)
    ).fetchall()


def groups_on_postgres(pg, group_expr='"project"', timeout=120.0) -> dict:
    return dict(on_postgres(pg, GROUPED, timeout, group_expr=group_expr))


def days_on_postgres(pg, zone: str, timeout: float) -> dict:
    groups = groups_on_postgres(pg, upstream_day_expression(zone), timeout)
    return {day.date(): total for day, total in groups.items()}


def by_day_on_postgres(pg, start: float, end: float, timeout: float = 120.0) -> ByDay:
    """The query's row for the one user, trimmed to the range's days as upstream's Ruby does."""
    rows = on_postgres(pg, BY_DAY, timeout, range_begin=number(start), range_end=number(end))
    days = math.ceil((end - start) / DAY_SECONDS)
    if not rows:  # no heartbeat in range: no row, where the port gives zeros
        return ByDay(0.0, (0.0,) * days)
    _, other, *ai = rows[0]
    return ByDay(other, tuple(ai[:days]))


def both(load_bare, load_pg, rows):
    """The same heartbeats, in the same order, on both sides."""
    load_bare(rows)
    load_pg(rows)


def at(times, projects=None):
    """Heartbeats at exactly `times`, which may lie outside the model's accepted band."""
    projects = projects or ["demo"] * len(times)
    return [
        heartbeat(project=project).model_copy(update={"time": time})
        for time, project in zip(times, projects, strict=True)
    ]


# --- Rounding: the open item of section 7.3 ------------------------------------------------------


def test_a_float_cast_to_integer_rounds_half_to_even_and_a_decimal_half_away(pg, shared):
    # The server total is `SUM(...)::integer`. section 7.3 observed on DuckDB that a float8 of 0.5,
    # 1.5 and 2.5 gives 0, 2 and 2 and a decimal sum of 0.5 gives 1; `server_integer` relies on it.
    sql = (
        "SELECT CAST(CAST('0.5' AS float8) AS integer), CAST(CAST('1.5' AS float8) AS integer), "
        "CAST(CAST('2.5' AS float8) AS integer), CAST(CAST('0.5' AS numeric) AS integer)"
    )
    assert pg.execute(sql).fetchall() == [(0, 2, 2, 1)]
    assert shared.execute(sql).fetchall() == [(0, 2, 2, 1)]


# --- Goldens: the arithmetic is in the comments of tests/durations/test_reference.py -------------


def test_a_working_day_totals_360(load_bare, load_pg, shared, pg):
    # Gaps 30, 30, 40, 300, 20, 29,580. Credits 30 + 30 + 40 + 120 + 20 + 120 = 360.
    both(load_bare, load_pg, at([EPOCH + offset for offset in (0, 30, 60, 100, 400, 420, 30_000)]))
    assert on_postgres(pg, UNGROUPED) == [(360.0,)]
    assert engine_total(shared) == 360.0


def test_no_heartbeats_total_zero(load_bare, load_pg, shared, pg):
    both(load_bare, load_pg, [])
    assert on_postgres(pg, UNGROUPED) == [(0.0,)]
    assert engine_total(shared) == 0.0


def test_times_outside_the_server_range_are_dropped(load_bare, load_pg, shared, pg):
    # -10, 0, 10 and 253,402,300,800 leave 0 and 10.
    both(load_bare, load_pg, at([-10.0, 0.0, 10.0, 253_402_300_800.0]))
    assert on_postgres(pg, UNGROUPED) == [(10.0,)]
    assert engine_total(shared) == 10.0


def test_a_gap_between_groups_is_lost(load_bare, load_pg, shared, pg):
    # a at 0, b at 100, a at 200: a earns the capped 120 and b earns 0.
    both(load_bare, load_pg, at([EPOCH, EPOCH + 100, EPOCH + 200], ["a", "b", "a"]))
    assert groups_on_postgres(pg) == {"a": 120.0, "b": 0.0}
    assert engine_groups(shared) == {"a": 120.0, "b": 0.0}


def test_a_null_group_is_a_group(load_bare, load_pg, shared, pg):
    # No project at 0 and 10, a at 5: the NULL group earns 10 and a earns 0.
    both(load_bare, load_pg, at([EPOCH, EPOCH + 5, EPOCH + 10], [None, "a", None]))
    assert groups_on_postgres(pg) == {None: 10.0, "a": 0.0}
    assert engine_groups(shared) == {None: 10.0, "a": 0.0}


def test_a_gap_across_local_midnight_is_lost(load_bare, load_pg, shared, pg):
    # Kolkata midnight is 1,699,986,600. Heartbeats 60 and 30 s before it and 30 and 90 s after:
    # the days earn 30 and 60. This is where Postgres's `AT TIME ZONE` meets DuckDB's ICU.
    both(load_bare, load_pg, at([KOLKATA_MIDNIGHT + offset for offset in (-60, -30, 30, 90)]))
    expected = {date(2023, 11, 14): 30.0, date(2023, 11, 15): 60.0}
    assert days_on_postgres(pg, KOLKATA, 120.0) == expected
    assert engine_groups(shared, 120.0, group_by=("day",), tz=KOLKATA) == expected


def test_the_slices_and_the_ai_split(load_bare, load_pg, shared, pg):
    # The golden of tests/durations/test_by_day.py: AI by day 70, 120, 220 and other 80.
    points = [(0, "coding"), (30, "coding"), (100, "ai coding"), (86_410, "ai coding")]
    points += [(86_460, "coding"), (172_805, "ai coding"), (172_905, "ai coding")]
    rows = [
        heartbeat(category=category).model_copy(update={"time": EPOCH + offset})
        for offset, category in points
    ]
    both(load_bare, load_pg, rows)
    expected = ByDay(80.0, (70.0, 120.0, 220.0))
    end = EPOCH + 3 * DAY_SECONDS
    assert by_day_on_postgres(pg, EPOCH, end) == expected
    assert durations_by_day(shared, BARE, EPOCH, end) == expected


# --- Properties: the same inputs the DuckDB comparison draws, on Postgres -----------------------


@EXAMPLES
@given(rows=heartbeat_lists(), timeout=TIMEOUTS)
def test_every_generated_input_totals_the_same(load_bare, load_pg, shared, pg, rows, timeout):
    both(load_bare, load_pg, rows)
    assert on_postgres(pg, UNGROUPED, timeout) == [(engine_total(shared, timeout),)]


@EXAMPLES
@given(rows=heartbeat_lists(projects=PROJECTS), timeout=TIMEOUTS)
def test_every_generated_grouping_totals_the_same(load_bare, load_pg, shared, pg, rows, timeout):
    both(load_bare, load_pg, rows)
    assert groups_on_postgres(pg, timeout=timeout) == engine_groups(shared, timeout)


@EXAMPLES
@given(
    rows=heartbeat_lists(),
    timeout=TIMEOUTS,
    zone=st.sampled_from(ZONES),
    shift=st.integers(-250 * 86_400, 100 * 86_400),
)
def test_every_generated_day_grouping_totals_the_same(
    load_bare, load_pg, shared, pg, rows, timeout, zone, shift
):
    # The shift spreads the heartbeats over a year and a half, across daylight saving changes in
    # three of the four zones.
    both(load_bare, load_pg, [row.model_copy(update={"time": row.time + shift}) for row in rows])
    assert days_on_postgres(pg, zone, timeout) == engine_groups(
        shared, timeout, group_by=("day",), tz=zone
    )


@EXAMPLES
@given(
    rows=heartbeat_lists(projects=tuple(CATEGORIES)),
    back=st.integers(0, 2 * DAY_SECONDS * TICK),
    span=st.integers(0, 7 * DAY_SECONDS * TICK).map(lambda ticks: ticks / TICK),
    timeout=TIMEOUTS,
)
def test_every_generated_range_gives_the_same_days(
    load_bare, load_pg, shared, pg, rows, back, span, timeout
):
    rows = [row.model_copy(update={"category": CATEGORIES[row.project]}) for row in rows]
    both(load_bare, load_pg, rows)
    start = min((row.time for row in rows), default=EPOCH) - back / TICK
    end = start + span
    assert by_day_on_postgres(pg, start, end, timeout) == durations_by_day(
        shared, BARE, start, end, timeout
    )


@pytest.fixture(scope="module")
def with_id(shared):
    """`BARE` with `seq` as `id`, as tests/durations/test_reference.py makes it."""
    shared.execute(
        f"CREATE VIEW {WITH_ID} AS "
        f"SELECT seq AS id, 1 AS user_id, time, project, category FROM {BARE}"
    )


@EXAMPLES
@given(rows=heartbeat_lists(projects=PROJECTS), timeout=TIMEOUTS)
def test_every_generated_attribution_is_the_same(
    load_bare, load_pg, shared, with_id, pg, rows, timeout
):
    # `attributed_durations_by` has no port of its own beside the breakdown, so the other side is
    # DuckDB running the same text.
    both(load_bare, load_pg, rows)
    on_duckdb = dict(reference_rows(shared, ATTRIBUTED, WITH_ID, timeout, field_expr='"project"'))
    assert dict(on_postgres(pg, ATTRIBUTED, timeout, field_expr='"project"')) == on_duckdb
