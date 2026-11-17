import gzip
import io
import json
import zipfile

import ijson
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from heartline.ingest.container import open_dump
from heartline.ingest.stream import iter_items, read_header

ROWS = [
    {"time": 1_700_000_000.5, "entity": "/a.py", "lineno": 12, "is_write": True, "branch": None},
    {"time": 1_700_000_001, "entity": "/b é 😀.py", "lineno": None, "dependencies": ["x", "y"]},
    {"time": "2023-11-14T22:13:20+00:00", "nested": {"k": [1, 2.5, "z"]}},
]


def stream_of(document) -> io.BytesIO:
    return io.BytesIO(json.dumps(document).encode())


def test_items_of_a_nested_array_are_yielded_in_order():
    assert list(iter_items(stream_of({"heartbeats": ROWS}), "heartbeats.item")) == ROWS


def test_items_of_a_top_level_array():
    assert list(iter_items(stream_of(ROWS), "item")) == ROWS


def test_items_under_each_day_of_a_dump():
    days = {"days": [{"date": "2023-11-14", "heartbeats": ROWS[:2]}, {"heartbeats": ROWS[2:]}]}
    assert list(iter_items(stream_of(days), "days.item.heartbeats.item")) == ROWS


def test_a_prefix_that_matches_nothing_gives_nothing():
    assert list(iter_items(stream_of({"other": ROWS}), "heartbeats.item")) == []


def test_an_empty_array_gives_nothing():
    assert list(iter_items(stream_of({"heartbeats": []}), "heartbeats.item")) == []


def test_other_top_level_keys_are_skipped_wherever_they_are():
    document = {"export_info": {"total": 3}, "heartbeats": ROWS, "tail": [1, 2, 3]}
    assert list(iter_items(stream_of(document), "heartbeats.item")) == ROWS


class TestNumbers:
    """ijson hands back Decimal for non-integers unless told otherwise, `time` must be a float."""

    def test_a_fraction_is_a_float(self):
        [row] = iter_items(io.BytesIO(b'[{"time": 1700000000.123456}]'), "item")
        assert type(row["time"]) is float
        assert row["time"] == 1_700_000_000.123456

    def test_an_integer_stays_an_integer(self):
        [row] = iter_items(io.BytesIO(b'[{"time": 1700000000, "n": 1234567890123456789}]'), "item")
        assert (type(row["time"]), row["n"]) == (int, 1_234_567_890_123_456_789)

    def test_plain_ijson_would_have_returned_a_decimal(self):
        """The reason `use_float=True` is passed. If ijson changes this, the option can go."""
        [row] = ijson.items(io.BytesIO(b'[{"time": 1700000000.5}]'), "item")
        assert type(row["time"]).__name__ == "Decimal"

    def test_a_float_survives_the_round_trip_exactly(self):
        value = 1_700_000_000.123456789
        [row] = iter_items(io.BytesIO(json.dumps([{"time": value}]).encode()), "item")
        assert row["time"] == value


def test_rows_are_produced_lazily():
    """The first row arrives before the rest of the stream has been read."""
    first = json.dumps(ROWS[0]).encode()
    stream = io.BytesIO(b'{"heartbeats": [' + first + b", " + json.dumps(ROWS[1]).encode() * 5000)
    rows = iter_items(stream, "heartbeats.item", read_size=16)
    assert next(rows) == ROWS[0]
    assert stream.tell() < len(stream.getvalue()) // 2


def test_truncated_input_raises_once_the_good_rows_are_read():
    stream = io.BytesIO(json.dumps({"heartbeats": ROWS}).encode()[:-30])
    rows = iter_items(stream, "heartbeats.item")
    assert next(rows) == ROWS[0]
    with pytest.raises(ijson.JSONError):
        list(rows)


rows_strategy = st.lists(
    st.fixed_dictionaries(
        {"time": st.floats(1e9, 2e9, exclude_max=True), "entity": st.text(max_size=20)},
        optional={"lineno": st.integers(-(2**31), 2**31 - 1) | st.none()},
    ),
    max_size=12,
)


@settings(deadline=None, max_examples=50)
@given(rows_strategy, st.integers(1, 200))
def test_the_rows_do_not_depend_on_the_read_buffer_size(rows, read_size):
    document = {"heartbeats": rows}
    expected = list(iter_items(stream_of(document), "heartbeats.item"))
    assert list(iter_items(stream_of(document), "heartbeats.item", read_size)) == expected
    assert expected == rows


@pytest.mark.parametrize("wrap", ["plain", "gzip", "zip"])
@settings(deadline=None, max_examples=20)
@given(rows=rows_strategy, read_size=st.integers(1, 200))
def test_the_rows_do_not_depend_on_the_buffer_size_in_any_container(
    wrap, rows, read_size, tmp_path_factory
):
    content = json.dumps({"heartbeats": rows}).encode()
    path = tmp_path_factory.mktemp("container") / "dump"
    if wrap == "plain":
        path.write_bytes(content)
    elif wrap == "gzip":
        path.write_bytes(gzip.compress(content))
    else:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("export.json", content)
    with open_dump(path) as stream:
        assert list(iter_items(stream, "heartbeats.item", read_size)) == rows


HEADER_KEYS = ("start_time", "total_seconds")


def header_of(document, read_size=65536):
    return read_header(stream_of(document), HEADER_KEYS, "heartbeats", read_size)


class TestReadHeader:
    def test_values_before_the_rows_are_returned_with_their_types(self):
        document = {"start_time": "2023-11-14", "total_seconds": 90, "heartbeats": ROWS}
        assert header_of(document) == {"start_time": "2023-11-14", "total_seconds": 90}

    def test_a_fraction_is_a_float_and_null_is_kept(self):
        document = {"start_time": None, "total_seconds": 90.5, "heartbeats": []}
        assert header_of(document) == {"start_time": None, "total_seconds": 90.5}

    def test_a_key_that_is_not_asked_for_is_left_out(self):
        document = {"user_id": 1, "start_time": "x", "total_seconds": 2, "heartbeats": []}
        assert header_of(document) == {"start_time": "x", "total_seconds": 2}

    def test_a_missing_key_is_missing_and_not_an_error(self):
        assert header_of({"start_time": "x", "heartbeats": []}) == {"start_time": "x"}

    def test_a_value_written_after_the_rows_is_not_read(self):
        document = {"start_time": "x", "heartbeats": ROWS, "total_seconds": 2}
        assert header_of(document) == {"start_time": "x"}

    def test_it_does_not_read_a_big_array_it_does_not_need(self):
        head = b'{"start_time": "x", "total_seconds": 2, "heartbeats": ['
        stream = io.BytesIO(head + json.dumps(ROWS[0]).encode() * 50_000)
        found = read_header(stream, HEADER_KEYS, "heartbeats", read_size=64)
        assert found == {"start_time": "x", "total_seconds": 2}
        assert stream.tell() < 1_000

    def test_an_object_value_is_ignored(self):
        document = {"start_time": {"nested": 1}, "total_seconds": 2, "heartbeats": []}
        assert header_of(document) == {"total_seconds": 2}

    def test_a_nested_key_of_the_same_name_is_not_a_header_value(self):
        document = {"info": {"start_time": "inner"}, "start_time": "outer", "heartbeats": []}
        assert header_of(document) == {"start_time": "outer"}

    @given(st.integers(1, 200))
    def test_the_read_size_does_not_change_the_result(self, read_size):
        document = {"start_time": "2023-11-14", "total_seconds": 90, "heartbeats": ROWS}
        assert header_of(document, read_size) == header_of(document)
