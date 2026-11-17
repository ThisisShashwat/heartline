"""Pins how a float total becomes the integer a server reports (architecture.md section 7.3)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from durations.spec import credit_rows
from factories import EPOCH, TICK, heartbeat
from heartline.durations.base import EngineParams, server_integer
from heartline.durations.hackatime import Hackatime

HALVES = [(0.5, 0), (1.5, 2), (2.5, 2), (3.5, 4), (0.4999, 0), (0.5001, 1), (119.5, 120)]


@pytest.mark.parametrize(("seconds", "whole"), HALVES)
def test_half_goes_to_the_even_neighbour(seconds, whole):
    assert server_integer(seconds) == whole


@pytest.mark.parametrize(("seconds", "whole"), HALVES)
def test_duckdb_casts_a_double_the_same_way(shared, seconds, whole):
    cast = shared.execute("SELECT CAST(?::DOUBLE AS INTEGER)", [seconds]).fetchone()[0]
    assert cast == whole


# Multiples of 1/1024 s, and exact halves, which one multiple in 512 would be by chance.
TOTALS = st.one_of(
    st.integers(0, 100_000 * TICK).map(lambda ticks: ticks / TICK),
    st.integers(0, 100_000).map(lambda whole: whole + 0.5),
)


@given(seconds=TOTALS)
def test_server_integer_equals_a_double_cast_for_any_total(shared, seconds):
    cast = shared.execute("SELECT CAST(?::DOUBLE AS INTEGER)", [seconds]).fetchone()[0]
    assert server_integer(seconds) == cast


def test_a_decimal_cast_rounds_half_away_from_zero_which_is_why_time_is_a_double(shared):
    # The same halves as a DECIMAL: 0.5 gives 1 and 2.5 gives 3, so a DECIMAL `time` or a DECIMAL
    # sum would disagree with a server that sums floats.
    casts = shared.execute(
        "SELECT CAST(0.5::DECIMAL(18, 3) AS INTEGER), CAST(2.5::DECIMAL(18, 3) AS INTEGER)"
    ).fetchone()
    assert casts == (1, 3)
    column = shared.execute(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_name = 'heartbeats' AND column_name = 'time'"
    ).fetchone()
    assert column == ("DOUBLE",)


@pytest.mark.parametrize(("offset", "whole"), [(0.5, 0), (1.5, 2), (2.5, 2), (3.5, 4)])
def test_an_engine_total_rounds_like_the_server(load, shared, offset, whole):
    # Two heartbeats `offset` seconds apart credit exactly `offset`, under the timeout.
    load(
        [
            heartbeat(time=EPOCH, entity="/a"),
            heartbeat(time=EPOCH + offset, entity="/b"),
        ]
    )
    credits = Hackatime().credits(shared, "heartbeats", EngineParams())
    total = sum(row[3] for row in credit_rows(credits))
    assert total == offset
    assert server_integer(total) == whole
    assert credits.aggregate("CAST(sum(credit_s) AS INTEGER)").fetchall() == [(whole,)]
