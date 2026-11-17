"""The Hackatime engine held to the query copied from Hackatime's source (durations/reference/).

The reference file is plain Postgres SQL and DuckDB runs it unchanged. Over the same heartbeats it
must give the same total as the engine, to the last bit.
"""

import pytest
from hypothesis import given

from durations.reference import reference_total
from durations.spec import BARE
from factories import EPOCH, TIMEOUTS, heartbeat, heartbeat_lists
from heartline.durations.base import EngineParams
from heartline.durations.hackatime import Hackatime

ENGINE = Hackatime()
UNGROUPED = "hackatime_ungrouped.sql"
WITH_ID = "reference_heartbeats"


@pytest.fixture(scope="module")
def with_id(shared, load_bare):
    """`BARE` with `seq` as `id`, the column the upstream query orders by."""
    shared.execute(f"CREATE VIEW {WITH_ID} AS SELECT seq AS id, time FROM {BARE}")


def engine_total(shared, timeout=None):
    credits = ENGINE.credits(shared, BARE, EngineParams(timeout_s=timeout))
    return credits.aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]


def upstream_total(shared, timeout=120.0):
    return reference_total(shared, UNGROUPED, WITH_ID, timeout)


def load_at(load_bare, times):
    """Heartbeats at exactly `times`, which may lie outside the model's accepted band."""
    load_bare([heartbeat().model_copy(update={"time": time}) for time in times])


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
