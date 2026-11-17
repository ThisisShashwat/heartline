"""Verifying a listing: a synthetic one whose total comes from the spec, and tampered ones."""

import json

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from durations.spec import spec_credits
from factories import EPOCH, TICK, heartbeat_lists
from heartline.durations.base import server_integer
from heartline.durations.verify import verify_listing

START = EPOCH - 1000
END = EPOCH + 100_000


def row(n, time, **fields):
    """A listing row with only the keys the reader needs. The rest of the shape is the fixture's."""
    return {
        "id": n,
        "time": time,
        "entity": f"/f{n}.py",
        "type": "file",
        "category": "coding",
        "project": "demo",
        "source_type": "direct_entry",
        "deleted_at": None,
    } | fields


def listing(tmp_path, times, total, start=START, end=END, rows=None):
    path = tmp_path / "listing.json"
    body = rows or [row(n, time) for n, time in enumerate(times)]
    header = {"start_time": start, "end_time": end, "total_seconds": total}
    path.write_text(json.dumps({**header, "heartbeats": body}))
    return path


def spec_total(times, timeout=120.0):
    """The server's number for these times: the executable spec, summed and rounded."""
    credits = spec_credits(list(enumerate(times, 1)), timeout)
    return server_integer(sum(credit[3] for credit in credits))


def test_a_listing_whose_total_comes_from_the_spec_matches(tmp_path):
    # Gaps 30, 30, 310 and 10: credits 30 + 30 + 120 + 10 = 190.
    times = [EPOCH, EPOCH + 30, EPOCH + 60, EPOCH + 370, EPOCH + 380]
    result = verify_listing(listing(tmp_path, times, total=190))
    assert (result.server_s, result.computed_whole_s, result.difference_s) == (190, 190, 0)
    assert result.matches
    assert (result.heartbeats, result.deleted, result.rejected) == (5, 0, 0)
    assert result.fidelity == "reference-sql"


def test_a_tampered_total_does_not_match(tmp_path):
    times = [EPOCH, EPOCH + 30, EPOCH + 60, EPOCH + 370, EPOCH + 380]
    result = verify_listing(listing(tmp_path, times, total=200))
    assert not result.matches
    assert result.difference_s == -10  # heartline computed 190, the server said 200


def test_a_total_too_small_is_a_positive_difference(tmp_path):
    times = [EPOCH, EPOCH + 30]
    result = verify_listing(listing(tmp_path, times, total=5))
    assert (result.computed_whole_s, result.difference_s) == (30, 25)


def test_the_float_total_and_its_whole_form_round_half_to_even(tmp_path):
    # One gap of 2.5 s: the server style total is 2, so a listing that says 2 matches.
    result = verify_listing(listing(tmp_path, [EPOCH, EPOCH + 2.5], total=2))
    assert (result.computed_s, result.computed_whole_s, result.matches) == (2.5, 2, True)


def test_a_heartbeat_at_end_time_counts_and_one_after_it_does_not(tmp_path):
    # The server selects `time >= start AND time <= end`. Heartbeats at 0, 50, 100 and 101 with
    # the window [0, 100]: the one at 101 is outside, so the credits are 50 + 50 = 100.
    times = [EPOCH, EPOCH + 50, EPOCH + 100, EPOCH + 101]
    result = verify_listing(listing(tmp_path, times, total=100, start=EPOCH, end=EPOCH + 100))
    assert (result.heartbeats, result.computed_whole_s, result.matches) == (3, 100, True)


def test_the_first_heartbeat_inside_the_window_credits_nothing(tmp_path):
    # Heartbeats at -10, 0 and 20 with the window [0, 100]: the one at -10 is outside, so 0 is the
    # first and credits nothing, and the total is just the 20 s gap.
    times = [EPOCH - 10, EPOCH, EPOCH + 20]
    result = verify_listing(listing(tmp_path, times, total=20, start=EPOCH, end=EPOCH + 100))
    assert (result.heartbeats, result.matches) == (2, True)


def test_iso_times_with_an_offset_are_read(tmp_path):
    # A day in India, 2023-11-15 from 00:00 to 23:59:59.999 at +05:30, is 2023-11-14 18:30Z to
    # 2023-11-15 18:29:59.999Z. EPOCH, 2023-11-14 22:13:20Z, is inside it. The day before is not.
    times = [EPOCH, EPOCH + 60]
    day = {"start": "2023-11-15T00:00:00.000+05:30", "end": "2023-11-15T23:59:59.999+05:30"}
    result = verify_listing(listing(tmp_path, times, total=60, **day))
    assert (result.heartbeats, result.matches, result.window[0]) == (2, True, 1699986600.0)
    before = {"start": "2023-11-14T00:00:00.000+05:30", "end": "2023-11-14T23:59:59.999+05:30"}
    assert verify_listing(listing(tmp_path, times, total=0, **before)).heartbeats == 0


def test_an_empty_listing_totals_zero(tmp_path):
    # No heartbeat in the file is a valid listing: the server's total is 0 and so is ours.
    result = verify_listing(listing(tmp_path, [], total=0))
    assert (result.heartbeats, result.computed_s, result.matches) == (0, 0.0, True)
    assert result.fidelity == "reference-sql"
    assert not verify_listing(listing(tmp_path, [], total=7)).matches


def test_a_listing_of_only_deleted_rows_totals_zero(tmp_path):
    body = [row(0, EPOCH, deleted_at="2023-11-15T00:00:00.000Z")]
    result = verify_listing(listing(tmp_path, [], total=0, rows=body))
    assert (result.heartbeats, result.deleted, result.matches) == (0, 1, True)


def test_soft_deleted_rows_are_counted_apart_from_other_rejects(tmp_path):
    # A deleted row is not counted by the server and so is no cause of a difference. A row with no
    # `time` is rejected for a real reason and is reported as such.
    body = [
        row(0, EPOCH),
        row(1, EPOCH + 30),
        row(2, EPOCH + 40, deleted_at="2023-11-15T00:00:00.000Z"),
        {"id": 3, "entity": "/x.py", "type": "file"},
    ]
    result = verify_listing(listing(tmp_path, [], total=30, rows=body))
    assert (result.heartbeats, result.deleted, result.rejected) == (2, 1, 1)
    assert result.matches


def test_a_timeout_can_be_tried(tmp_path):
    # A 300 s gap: 120 at the server's timeout, 300 at 900 s.
    path = listing(tmp_path, [EPOCH, EPOCH + 300], total=300)
    assert verify_listing(path, timeout_s=900).matches
    assert not verify_listing(path).matches


@pytest.mark.parametrize("missing", ["start_time", "end_time", "total_seconds"])
def test_a_listing_without_a_header_value_is_refused(tmp_path, missing):
    path = tmp_path / "listing.json"
    header = {"start_time": START, "end_time": END, "total_seconds": 0}
    del header[missing]
    path.write_text(json.dumps({**header, "heartbeats": []}))
    # Detection needs `total_seconds` and `heartbeats`, so the format is passed by the verifier.
    with pytest.raises(ValueError, match=missing):
        verify_listing(path)


@pytest.mark.parametrize("total", [1.5, "90", None, True])
def test_a_total_that_is_not_whole_seconds_is_refused(tmp_path, total):
    with pytest.raises(ValueError, match="total_seconds is not a whole number"):
        verify_listing(listing(tmp_path, [EPOCH, EPOCH + 10], total=total))


def test_a_start_that_is_not_a_time_is_refused(tmp_path):
    with pytest.raises(ValueError, match="start_time is not a time"):
        verify_listing(listing(tmp_path, [EPOCH], total=0, start="yesterday"))


def test_a_file_that_is_not_a_listing_is_refused(tmp_path):
    path = tmp_path / "other.json"
    path.write_text(json.dumps([{"time": EPOCH}]))
    with pytest.raises(ValueError, match="not a Hackatime listing"):
        verify_listing(path)


@settings(
    deadline=None, max_examples=25, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(rows=heartbeat_lists(max_size=25), tick=st.integers(0, TICK - 1))
def test_any_listing_with_a_spec_total_matches_and_a_tampered_one_does_not(tmp_path, rows, tick):
    times = [beat.time for beat in rows]
    total = spec_total(times)
    path = listing(tmp_path, times, total, start=EPOCH - 1, end=EPOCH + 40 * 86_400)
    assert verify_listing(path).matches
    tampered = listing(
        tmp_path, times, total + 1 + tick % 3, start=EPOCH - 1, end=EPOCH + 40 * 86_400
    )
    assert not verify_listing(tampered).matches
