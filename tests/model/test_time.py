from datetime import UTC, datetime, timedelta, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.model.time import (
    EPOCH_MAX,
    EPOCH_MIN,
    SUBSECOND_SCALES,
    WINDOWS_EPOCH_OFFSET,
    InvalidTime,
    normalize_time,
)

# 1700000000 is 2023-11-14T22:13:20Z.
SECONDS = 1_700_000_000.0


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(1_700_000_000, SECONDS, id="int seconds"),
        pytest.param(1_700_000_000.25, 1_700_000_000.25, id="float seconds"),
        pytest.param("1700000000.5", 1_700_000_000.5, id="numeric string"),
        pytest.param("  1700000000 ", SECONDS, id="padded numeric string"),
        pytest.param("1700000000.", SECONDS, id="trailing dot"),
        pytest.param(1_700_000_000_123, 1_700_000_000.123, id="milliseconds"),
        pytest.param(1_700_000_000_123_456, 1_700_000_000.123456, id="microseconds"),
        pytest.param(1_700_000_000_123_456_789, 1_700_000_000.123456789, id="nanoseconds"),
        pytest.param(13_344_473_600, SECONDS, id="1601 epoch"),
        pytest.param("2023-11-14T22:13:20Z", SECONDS, id="iso utc z"),
        pytest.param("2023-11-14T22:13:20+00:00", SECONDS, id="iso utc offset"),
        pytest.param("2023-11-15T03:43:20+05:30", SECONDS, id="iso positive offset"),
        pytest.param("2023-11-14T17:13:20-05:00", SECONDS, id="iso negative offset"),
        pytest.param("2023-11-14T22:13:20.5Z", SECONDS + 0.5, id="iso fraction"),
        pytest.param(EPOCH_MIN, float(EPOCH_MIN), id="lower bound is inclusive"),
        pytest.param(EPOCH_MAX - 0.5, EPOCH_MAX - 0.5, id="just below upper bound"),
    ],
)
def test_accepts(value, expected):
    assert normalize_time(value) == pytest.approx(expected, rel=1e-12, abs=0)


def test_result_is_a_float():
    assert type(normalize_time(1_700_000_000)) is float


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        pytest.param(EPOCH_MIN - 1, "is not epoch seconds", id="below lower bound"),
        pytest.param(EPOCH_MAX, "is not epoch seconds", id="upper bound is exclusive"),
        pytest.param(0, "is not epoch seconds", id="zero"),
        pytest.param(-1_700_000_000, "is not epoch seconds", id="negative"),
        pytest.param(1e30, "is not epoch seconds", id="far too large"),
        pytest.param(float("nan"), "not a finite number", id="nan"),
        pytest.param(float("inf"), "not a finite number", id="inf"),
        pytest.param(10**400, "not a finite number", id="int beyond float range"),
        pytest.param("1" * 400, "not a finite number", id="numeric string beyond float range"),
        pytest.param(True, "not bool", id="bool"),
        pytest.param(None, "not NoneType", id="none"),
        pytest.param([1_700_000_000], "not list", id="list"),
        pytest.param("", "not a number or an ISO 8601", id="empty string"),
        pytest.param("yesterday", "not a number or an ISO 8601", id="garbage"),
        pytest.param("nan", "not a number or an ISO 8601", id="nan string"),
        pytest.param("1.7e9", "not a number or an ISO 8601", id="exponent string"),
        pytest.param("2023-11-14", "no UTC offset", id="date only"),
        pytest.param("2023-11-14T22:13:20", "no UTC offset", id="naive datetime"),
        pytest.param("1999-12-31T23:59:59+00:00", "is not epoch seconds", id="iso before band"),
        pytest.param("2040-01-01T00:00:00Z", "is not epoch seconds", id="iso after band"),
    ],
)
def test_rejects_with_a_reason(value, reason):
    with pytest.raises(InvalidTime, match=reason):
        normalize_time(value)


def test_long_values_are_truncated_in_the_reason():
    with pytest.raises(InvalidTime) as error:
        normalize_time("x" * 10_000)
    assert len(str(error.value)) < 200


def test_invalid_time_is_a_value_error():
    assert issubclass(InvalidTime, ValueError)


IN_BAND_SECONDS = st.floats(EPOCH_MIN, EPOCH_MAX, exclude_max=True)
IN_BAND_INTEGERS = st.integers(EPOCH_MIN, EPOCH_MAX - 1)

# Gaps between the five accepted bands, with a 1 to 2 percent margin so rounding at an edge
# cannot make a value land inside a band.
OUTSIDE_EVERY_BAND = st.one_of(
    st.floats(-1e30, 9.9e8),
    st.floats(2.02e9, 1.2e10),
    st.floats(1.4e10, 9.9e11),
    st.floats(2.02e12, 9.9e14),
    st.floats(2.02e15, 9.9e17),
    st.floats(2.02e18, 1e30),
)

FIXED_OFFSETS = st.integers(-14 * 60, 14 * 60).map(lambda m: timezone(timedelta(minutes=m)))
MOMENTS_IN_BAND = st.datetimes(
    min_value=datetime(2001, 9, 10),
    max_value=datetime(2033, 5, 17),
    timezones=FIXED_OFFSETS,
)


@given(IN_BAND_SECONDS)
def test_seconds_in_band_are_unchanged(seconds):
    assert normalize_time(seconds) == seconds


@given(IN_BAND_INTEGERS, st.sampled_from(SUBSECOND_SCALES))
def test_scaled_seconds_normalise_back(seconds, scale):
    # Integer seconds times 1e3, 1e6 or 1e9 are exact doubles, so equality holds.
    assert normalize_time(seconds * scale) == seconds


@given(IN_BAND_INTEGERS)
def test_1601_timestamps_normalise_back(seconds):
    assert normalize_time(seconds + WINDOWS_EPOCH_OFFSET) == seconds


@given(OUTSIDE_EVERY_BAND)
def test_values_outside_every_band_are_rejected(value):
    with pytest.raises(InvalidTime):
        normalize_time(value)


@given(IN_BAND_SECONDS)
def test_numeric_strings_equal_numbers(seconds):
    assert normalize_time(repr(seconds)) == seconds


@given(MOMENTS_IN_BAND)
def test_iso_strings_with_an_offset_equal_the_timestamp(moment):
    assert normalize_time(moment.isoformat()) == moment.timestamp()


@given(MOMENTS_IN_BAND)
def test_iso_z_suffix_equals_the_timestamp(moment):
    text = moment.astimezone(UTC).isoformat().replace("+00:00", "Z")
    assert normalize_time(text) == moment.timestamp()
