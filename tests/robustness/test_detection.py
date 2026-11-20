"""`detect_format` and the streaming helpers on bytes that are not what they should be.

Detection promises a format name or None, for any bytes: a file that is not JSON, not UTF-8 or cut
off is "none of them", and the runner turns that into one message that lists the formats.
"""

import contextlib
import io
import json

from hypothesis import given, settings
from hypothesis import strategies as st

from heartline.ingest.detect import detect_format
from heartline.ingest.runner import IMPORT_ERRORS, READERS
from heartline.ingest.stream import iter_items, read_header
from robustness.sources import JSON_VALUES


@settings(max_examples=300)
@given(st.binary(max_size=200))
def test_any_bytes_are_a_format_name_or_none(data):
    assert detect_format(io.BytesIO(data)) in {*READERS, None}


@settings(max_examples=300)
@given(JSON_VALUES)
def test_any_json_document_is_a_format_name_or_none(value):
    text = json.dumps(value).encode()
    assert detect_format(io.BytesIO(text)) in {*READERS, None}


@settings(max_examples=200)
@given(
    keys=st.lists(
        st.sampled_from(["export_info", "synthetic", "days", "total_seconds", "heartbeats", "x"]),
        max_size=6,
    ),
    values=st.lists(JSON_VALUES, min_size=6, max_size=6),
    cut=st.integers(0, 400),
)
def test_a_document_with_the_keys_of_a_format_cut_anywhere_is_a_name_or_none(keys, values, cut):
    text = json.dumps(dict(zip(keys, values, strict=False))).encode()[:cut]
    assert detect_format(io.BytesIO(text)) in {*READERS, None}


@settings(max_examples=200)
@given(st.binary(max_size=200))
def test_iter_items_and_read_header_raise_only_what_the_runner_documents(data):
    for call in (
        lambda: list(iter_items(io.BytesIO(data), "heartbeats.item")),
        lambda: read_header(io.BytesIO(data), ("total_seconds",), "heartbeats"),
    ):
        with contextlib.suppress(IMPORT_ERRORS):
            call()
