"""A row of a file somebody else wrote never makes a reader raise (docs/robustness.md).

A reader's `parse_row` gets anything JSON can hold, and answers with a `Heartbeat` or with a
`Rejected` that says why. Three kinds of input are tried for each reader: any JSON value, an object
with names the reader knows and values of any type, and one of the reader's own rows with a single
field spoiled (a wrong type in a column the reader derives from, which is where a reader written
for strings meets a list).
"""

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from heartline.ingest.formats import hackatime_api
from heartline.ingest.rows import Rejected, map_row
from heartline.model.heartbeat import Heartbeat
from robustness.sources import JSON_VALUES, READERS, any_row

INDEX = 7

by_name = pytest.mark.parametrize(
    ("reader", "rows"), READERS, ids=[reader.SOURCE_FORMAT for reader, _ in READERS]
)


@by_name
@settings(max_examples=300)
@given(data=st.data())
def test_parse_row_answers_a_heartbeat_or_a_reject_with_a_reason(reader, rows, data):
    raw = data.draw(any_row(reader, rows))
    result = reader.parse_row(INDEX, raw)
    assert isinstance(result, Heartbeat | Rejected)
    if isinstance(result, Rejected):
        assert result.index == INDEX
        assert isinstance(result.reason, str)
        assert result.reason


@by_name
@settings(max_examples=100)
@given(data=st.data())
def test_a_reject_keeps_the_row_as_the_file_had_it(reader, rows, data):
    raw = data.draw(any_row(reader, rows))
    result = reader.parse_row(INDEX, raw)
    if isinstance(result, Rejected) and reader is not hackatime_api:
        assert result.raw is raw


@by_name
@settings(max_examples=100)
@given(value=JSON_VALUES.filter(lambda value: not isinstance(value, dict)))
def test_a_row_that_is_not_an_object_is_a_reject(reader, rows, value):
    result = reader.parse_row(INDEX, value)
    assert isinstance(result, Rejected)
    assert result.reason


@settings(max_examples=100)
@given(extra=st.text(min_size=1, max_size=10), value=JSON_VALUES)
def test_map_row_names_a_key_it_does_not_know(extra, value):
    accepted = frozenset({"time", "entity"})
    assume(extra not in accepted)
    result = map_row(INDEX, {"time": 1_700_000_000, extra: value}, "x", accepted)
    assert isinstance(result, Rejected)
    assert extra in result.reason
