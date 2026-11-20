"""How a number, a time and a count are written, which both renderings share (T071)."""

import pytest

from heartline.report.format import count, day_of, duration, edge, moment, share, text


@pytest.mark.parametrize(
    ("seconds", "written"),
    [
        (0, "0s"),
        (59.4, "59s"),
        (59.5, "1m 00s"),  # half to even, as the server's integer is
        (60, "1m 00s"),
        (3599.6, "1h 00m 00s"),
        (3661, "1h 01m 01s"),
        (100_000, "27h 46m 40s"),
    ],
)
def test_a_duration_is_written_in_the_largest_units_it_needs(seconds, written):
    assert duration(seconds) == written


@pytest.mark.parametrize(
    ("n", "written"), [(0, "0 days"), (1, "1 day"), (2, "2 days"), (1234, "1,234 days")]
)
def test_a_count_is_plural_except_for_one(n, written):
    assert count(n, "day") == written


def test_a_share_is_a_percentage_with_one_decimal_and_nothing_for_none():
    assert share(0.12345) == "12.3%"
    assert share(None) == ""


def test_a_bin_is_named_by_its_edges():
    assert edge(None, 0) == "0 s"
    assert edge(0, 120) == "0 to 120 s"
    assert edge(900, None) == "over 900 s"


def test_a_time_and_a_day_are_read_in_the_zone():
    seconds = 1_700_000_000.0  # 2023-11-14 22:13:20 UTC
    assert moment(seconds, "UTC") == "2023-11-14 22:13:20"
    assert moment(seconds, "Asia/Kolkata") == "2023-11-15 03:43:20"
    assert day_of(seconds, "UTC") == "2023-11-14"
    assert day_of(seconds, "Asia/Kolkata") == "2023-11-15"


def test_text_from_the_data_is_one_line_and_none_is_empty():
    assert text("a\nb\t c  d") == "a b c d"
    assert text(None) == ""
    assert text(7) == "7"
