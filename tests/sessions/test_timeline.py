"""The timeline of a window: every heartbeat up to a limit, time buckets beyond it.

The goldens are worked out by hand. Ten heartbeats at EPOCH + 5 to EPOCH + 14 s (EPOCH is a
multiple of 20) with a limit of 4 have a span of 9 s, so `needed` is 9 / (4 - 3) = 9 s and the
width is 10 s (1, 2 and 5 are under 9): the buckets are [EPOCH, +10) with the heartbeats at 5 to 9
and [EPOCH + 10, +20) with those at 10 to 14.
"""

import math
from collections import Counter

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from factories import EPOCH, dyadic_times, heartbeat
from heartline.durations.base import EngineParams
from heartline.sessions.timeline import MIN_LIMIT, Bucket, bucket_width, build_timeline

ALL = EngineParams()


def stored(load, offsets, **fields):
    """Replace the stored heartbeats with one at EPOCH plus each offset, each on its own entity."""
    load([heartbeat(time=EPOCH + at, entity=f"/f{n}.py", **fields) for n, at in enumerate(offsets)])


def timeline(shared, limit, params=ALL):
    return build_timeline(shared, "heartbeats", params, limit)


class TestPoints:
    def test_every_heartbeat_in_time_order_up_to_the_limit(self, shared, load):
        stored(load, [30, 10, 20], project="demo", language="Python", editor="vscode")
        result = timeline(shared, 4)
        assert (result.total, result.bucket_s, result.buckets) == (3, None, [])
        assert [point.time for point in result.points] == [EPOCH + 10, EPOCH + 20, EPOCH + 30]
        first = result.points[0]
        assert (first.category, first.type, first.entity) == ("coding", "file", "/f1.py")
        assert (first.project, first.language, first.editor) == ("demo", "Python", "vscode")

    def test_the_first_and_last_time(self, shared, load):
        stored(load, [30, 10, 20])
        result = timeline(shared, 10)
        assert (result.first, result.last) == (EPOCH + 10, EPOCH + 30)

    def test_equal_times_keep_their_seq_order(self, shared, load):
        stored(load, [5, 5, 5])
        result = timeline(shared, 10)
        assert [point.entity for point in result.points] == ["/f0.py", "/f1.py", "/f2.py"]
        seqs = [point.seq for point in result.points]
        assert seqs == sorted(seqs)

    def test_is_write_is_true_false_or_none(self, shared, load):
        load(
            [
                heartbeat(time=EPOCH, entity="/a", is_write=True),
                heartbeat(time=EPOCH + 1, entity="/b", is_write=False),
                heartbeat(time=EPOCH + 2, entity="/c", is_write=None),
            ]
        )
        assert [point.is_write for point in timeline(shared, 10).points] == [True, False, None]

    def test_nothing_in_an_empty_table(self, shared, load):
        load([])
        result = timeline(shared, 10)
        assert (result.total, result.first, result.last) == (0, None, None)
        assert (result.bucket_s, result.points, result.buckets) == (None, [], [])


class TestBuckets:
    def test_one_more_than_the_limit_is_buckets(self, shared, load):
        stored(load, range(5, 15))
        assert timeline(shared, 10).bucket_s is None  # at the limit: the heartbeats
        result = timeline(shared, 9)
        assert result.bucket_s is not None
        assert result.points == []

    def test_the_golden(self, shared, load):
        load(
            [
                heartbeat(
                    time=EPOCH + at,
                    entity=f"/f{at}.py",
                    category="ai coding" if at in (5, 6) else "coding",
                    is_write=at in (6, 11, 12),
                )
                for at in range(5, 15)
            ]
        )
        result = timeline(shared, 4)
        assert (result.total, result.first, result.last) == (10, EPOCH + 5, EPOCH + 14)
        assert result.bucket_s == 10.0
        assert result.points == []
        # [EPOCH, +10): the offsets 5 to 9, two of them `ai coding`, one write (6).
        # [EPOCH + 10, +20): 10 to 14, no `ai coding`, two writes (11, 12).
        assert result.buckets == [
            Bucket(EPOCH, EPOCH + 10, 5, 2, 1),
            Bucket(EPOCH + 10, EPOCH + 20, 5, 0, 2),
        ]

    def test_empty_buckets_are_left_out(self, shared, load):
        # 14 heartbeats, 13 of them in the first 13 s and one at 1,000 s. At limit 13 the span of
        # 1,000 s over 10 widths gives 100 s buckets, so nine empty ones lie between the two.
        stored(load, [*range(13), 1000])
        result = timeline(shared, 13)
        assert result.bucket_s == 100.0
        assert result.buckets == [
            Bucket(EPOCH, EPOCH + 100, 13, 0, 0),
            Bucket(EPOCH + 1000, EPOCH + 1100, 1, 0, 0),
        ]

    def test_a_bucket_is_as_wide_as_the_timeline_says(self, shared, load):
        stored(load, range(0, 100, 7))
        result = timeline(shared, 5)
        assert all(math.isclose(b.end - b.start, result.bucket_s) for b in result.buckets)

    def test_heartbeats_at_one_instant_are_one_bucket(self, shared, load):
        stored(load, [7] * 8)
        result = timeline(shared, 5)
        assert [bucket.heartbeats for bucket in result.buckets] == [8]
        assert result.bucket_s == 1e-6


class TestBucketWidth:
    @pytest.mark.parametrize(
        ("span", "limit", "width"),
        [
            (9, 4, 10.0),  # needed 9: 1, 2 and 5 are under it
            (12, 4, 20.0),
            (13_650, 4, 20_000.0),  # the synthetic day
            (2, 4, 2.0),  # exactly a step
            (2.0000001, 4, 5.0),
            (0.5, 4, 0.5),
            (1000, 13, 100.0),  # needed 1000 / 10 = 100, exactly a power of ten
            (999, 13, 100.0),  # 99.9 is under 100
            (1001, 13, 200.0),
            (0, 10, 1e-6),  # one instant: the smallest width
            (5e-7, 4, 1e-6),  # under a microsecond: the smallest width
            (86_400 * 365, 100, 500_000.0),  # a year in 97 widths: 325,154 s needs 500,000
        ],
    )
    def test_the_smallest_step_that_fits(self, span, limit, width):
        assert bucket_width(span, limit) == width

    @given(span=st.floats(1e-9, 1e10), limit=st.integers(MIN_LIMIT, 100_000))
    def test_it_is_a_step_that_fits_and_the_next_smaller_does_not(self, span, limit):
        width = bucket_width(span, limit)
        needed = max(span / (limit - 3), 1e-6)
        assert width >= needed
        mantissa = round(width / 10 ** math.floor(math.log10(width)), 6)
        assert mantissa in (1.0, 2.0, 5.0)
        # The step below 1 is 5 of the power below (half), below 2 is 1 (half), below 5 is 2 (0.4).
        smaller = width / 2.5 if mantissa == 5.0 else width / 2
        assert smaller < needed or width == 1e-6

    @given(span=st.floats(0, 1e10), limit=st.integers(MIN_LIMIT, 100_000))
    def test_a_longer_span_never_gets_a_narrower_bucket(self, span, limit):
        assert bucket_width(span * 2, limit) >= bucket_width(span, limit)


@settings(deadline=None)
@given(
    times=st.lists(dyadic_times(), min_size=5, max_size=120),
    limit=st.integers(MIN_LIMIT, 40),
)
def test_never_more_than_the_limit_and_every_heartbeat_in_one_bucket(shared, load, times, limit):
    load([heartbeat(time=at, entity=f"/f{n}.py") for n, at in enumerate(times)])
    result = timeline(shared, limit)
    if result.bucket_s is None:
        assert len(result.points) == len(times) <= limit
        return
    assert len(result.buckets) <= limit
    assert sum(bucket.heartbeats for bucket in result.buckets) == result.total == len(times)
    starts = [bucket.start for bucket in result.buckets]
    assert starts == sorted(set(starts))
    expected = Counter(math.floor(at / result.bucket_s) * result.bucket_s for at in times)
    assert {b.start: b.heartbeats for b in result.buckets} == dict(expected)


class TestNarrowing:
    def test_the_window_is_start_included_and_end_excluded(self, shared, load):
        stored(load, [0, 10, 20, 30])
        params = EngineParams(window=(EPOCH + 10, EPOCH + 30))
        result = timeline(shared, 10, params)
        assert [point.time for point in result.points] == [EPOCH + 10, EPOCH + 20]
        assert result.total == 2

    def test_a_scope_narrows_before_counting(self, shared, load):
        load(
            [
                heartbeat(time=EPOCH, entity="/a", category="coding"),
                heartbeat(time=EPOCH + 1, entity="/b", category="browsing"),
                heartbeat(time=EPOCH + 2, entity="/c", category="coding"),
            ]
        )
        result = timeline(shared, 10, EngineParams(scope="coding_only"))
        assert [point.entity for point in result.points] == ["/a", "/c"]

    def test_the_limit_counts_the_narrowed_heartbeats(self, shared, load):
        stored(load, range(20))
        params = EngineParams(window=(EPOCH, EPOCH + 5))
        assert timeline(shared, 5, params).bucket_s is None  # 5 heartbeats, limit 5

    def test_an_unknown_scope_is_a_value_error(self, shared, load):
        stored(load, [0])
        with pytest.raises(ValueError, match="unknown scope"):
            timeline(shared, 10, EngineParams(scope="nope"))

    @pytest.mark.parametrize("limit", [-1, 0, 1, MIN_LIMIT - 1])
    def test_a_limit_under_the_smallest_is_a_value_error(self, shared, load, limit):
        stored(load, [0])
        with pytest.raises(ValueError, match=f"limit must be at least {MIN_LIMIT}"):
            timeline(shared, limit)
