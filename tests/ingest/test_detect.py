import io
import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from budget import examples
from heartline.ingest.container import open_dump
from heartline.ingest.detect import API, CLI, DUMP, EXPORT, HEARTLINE, SYNTHETIC, detect_format

FIXTURES = Path(__file__).parents[1] / "fixtures"


def detect(document, read_size=65536):
    return detect_format(io.BytesIO(json.dumps(document).encode()), read_size)


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        ("hackatime-export/export.json", EXPORT),
        ("hackatime-api/listing.json", API),
        ("wakatime-dump/dump.json", DUMP),
        ("wakatime-cli-json/heartbeats.json", CLI),
    ],
)
def test_each_fixture_is_recognised(fixture, expected):
    with open_dump(FIXTURES / fixture) as stream:
        assert detect_format(stream) == expected


def test_a_top_level_array_is_wakatime_cli_json():
    assert detect([]) == CLI
    assert detect([{"time": 1}]) == CLI


def test_an_array_whose_first_row_names_its_source_format_is_a_heartline_export():
    # What `heartline privacy export` writes: a wakatime-cli row has no `source_format` key.
    assert detect([{"seq": 1, "source_format": "synthetic", "time": 1.0}]) == HEARTLINE
    assert detect([{"time": 1.0, "source_format": "hackatime-export"}]) == HEARTLINE
    assert detect([{"time": 1, "nested": {"a": [1, {"b": 2}]}, "source_format": "x"}]) == HEARTLINE


@pytest.mark.parametrize(
    "document",
    [
        [{"time": 1, "nested": {"source_format": "x"}}],  # a key deeper down is not the row's
        [{"time": 1}, {"source_format": "x"}],  # only the first row is looked at
        [1, {"source_format": "x"}],  # the first element is not an object
        [[{"source_format": "x"}]],
        [],
    ],
)
def test_only_a_key_of_the_first_row_counts(document):
    assert detect(document) == CLI


def test_an_array_cut_off_inside_its_first_row_is_still_taken_for_wakatime_cli_json():
    text = json.dumps([{"time": 1, "entity": "a", "source_format": "x"}]).encode()
    assert detect_format(io.BytesIO(text[:20])) == CLI  # cut inside another key
    assert detect_format(io.BytesIO(text[:40])) == CLI  # cut inside the key itself
    assert detect_format(io.BytesIO(text[:48])) == HEARTLINE  # after the key and its value


def test_export_info_gives_the_export_away_even_before_the_rows():
    assert detect({"export_info": {}, "heartbeats": []}) == EXPORT


def test_a_synthetic_entry_in_export_info_makes_the_file_synthetic():
    note = {"synthetic": {"profile": "human"}}
    assert detect({"export_info": note, "heartbeats": []}) == SYNTHETIC
    assert detect({"export_info": {"total_heartbeats": 5, **note}, "heartbeats": []}) == SYNTHETIC
    assert detect({"export_info": {**note, "total_heartbeats": 5}, "heartbeats": []}) == SYNTHETIC
    assert detect({"export_info": {"synthetic": True}, "heartbeats": []}) == SYNTHETIC


def test_only_a_key_of_export_info_itself_counts():
    deeper = {"date_range": {"synthetic": True}, "total_heartbeats": 5}
    assert detect({"export_info": deeper, "heartbeats": []}) == EXPORT
    assert detect({"synthetic": True, "heartbeats": []}) is None
    assert detect({"heartbeats": [], "export_info": {"synthetic": 1}}) is None  # rows came first


def test_a_file_cut_off_inside_export_info_is_still_an_export():
    text = json.dumps({"export_info": {"total_heartbeats": 5, "synthetic": {}}}).encode()
    assert detect_format(io.BytesIO(text[:30])) == EXPORT  # before the marker was seen
    assert detect_format(io.BytesIO(text[:60])) == SYNTHETIC  # after it


def test_days_gives_the_dump_away_after_a_range_object():
    assert detect({"range": {"start": "a"}, "days": []}) == DUMP


def test_the_api_needs_both_total_seconds_and_heartbeats():
    assert detect({"start_time": "a", "total_seconds": 1, "heartbeats": []}) == API
    assert detect({"total_seconds": 1}) is None
    assert detect({"start_time": "a", "heartbeats": []}) is None


def test_export_info_wins_over_the_api_keys():
    assert detect({"export_info": {}, "total_seconds": 1, "heartbeats": []}) == EXPORT


@pytest.mark.parametrize("document", [{}, {"heartbeats": [1, 2]}, {"other": 1}, 5, "text", None])
def test_anything_else_is_none(document):
    assert detect(document) is None


def test_a_nested_key_does_not_count():
    assert detect({"info": {"days": 1, "export_info": 2}, "heartbeats": []}) is None


@pytest.mark.parametrize("text", [b"", b"   ", b"{oops", b"not json", b"[1, 2"])
def test_text_that_is_not_json_gives_none_or_the_format_it_started_as(text):
    expected = CLI if text.startswith(b"[") else None
    assert detect_format(io.BytesIO(text)) == expected


def test_a_truncated_file_is_still_recognised_by_its_first_keys():
    text = json.dumps({"export_info": {"total_heartbeats": 5}, "heartbeats": [{"time": 1}] * 100})
    assert detect_format(io.BytesIO(text.encode()[:60])) == EXPORT


def test_it_does_not_read_a_big_array_it_does_not_need():
    head = b'{"heartbeats": ['
    stream = io.BytesIO(head + b'{"time": 1700000000.5}, ' * 50_000 + b'{"time": 1}]}')
    assert detect_format(stream, read_size=64) is None
    assert stream.tell() < 1_000


@examples(40)
@given(st.integers(1, 200), st.sampled_from([EXPORT, API, DUMP, CLI]))
def test_the_read_size_does_not_change_the_answer(read_size, expected):
    path = {
        EXPORT: "hackatime-export/export.json",
        API: "hackatime-api/listing.json",
        DUMP: "wakatime-dump/dump.json",
        CLI: "wakatime-cli-json/heartbeats.json",
    }[expected]
    with open_dump(FIXTURES / path) as stream:
        assert detect_format(stream, read_size) == expected
