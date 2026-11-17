import gzip
import io
import json
import zipfile
from pathlib import Path

import pytest

from heartline.ingest.container import open_dump
from heartline.ingest.formats.hackatime_api import (
    COLUMNS,
    IGNORED,
    RENAMES,
    SOURCE_FORMAT,
    parse_row,
    read,
    read_header,
)
from heartline.ingest.rows import Rejected
from heartline.model.heartbeat import Heartbeat

FIXTURE = Path(__file__).parents[2] / "fixtures" / "hackatime-api" / "listing.json"
SECONDS = 1_700_000_000.0


def read_file(path) -> list[Heartbeat | Rejected]:
    with open_dump(path) as stream:
        return list(read(stream))


@pytest.fixture(scope="module")
def results():
    return read_file(FIXTURE)


def readable(result) -> dict:
    """A result as plain data for the golden: nulls left out, rejects with their reason and row."""
    if isinstance(result, Heartbeat):
        return result.model_dump(exclude_none=True)
    return {"rejected_row": result.index, "reason": result.reason, "raw": result.raw}


def test_golden_of_the_fixture(results, snapshot):
    assert [readable(r) for r in results] == snapshot


def test_four_heartbeats_and_four_rejects(results):
    assert [type(r) for r in results] == [Heartbeat] * 4 + [Rejected] * 4


def test_the_rows_are_tagged_and_renamed(results):
    first, _, third, _ = results[:4]
    assert first.source_format == SOURCE_FORMAT
    assert (first.source_row_id, first.origin) == ("2001", "direct_entry")
    assert third.origin == "wakapi_import"


def test_the_float_time_and_the_millisecond_created_at(results):
    assert results[0].time == SECONDS + 0.25
    assert results[0].created_at == pytest.approx(SECONDS + 1.482)
    assert results[1].time == 1_700_000_030.123456


def test_project_root_count_is_carried_here(results):
    assert results[0].project_root_count == 1


def test_a_list_of_dependencies_is_kept_and_an_empty_one_stays_empty(results):
    assert results[0].dependencies == ["flask", "requests"]
    assert results[1].dependencies == []


def test_server_bookkeeping_and_the_ip_address_are_not_stored(results):
    stored = {name for row in results[:4] for name in row.model_dump(exclude_none=True)}
    for name in ("fields_hash", "user_id", "updated_at", "ip_address", "ja4_id", "ysws_program"):
        assert name not in stored
    assert "203.0.113.7" not in json.dumps([row.model_dump() for row in results[:4]])


def test_every_column_is_mapped_or_dropped_on_purpose():
    mapped = {RENAMES.get(name, name) for name in COLUMNS - IGNORED}
    assert mapped <= Heartbeat.model_fields.keys()


def test_the_columns_a_listing_cannot_carry():
    mapped = {RENAMES.get(name, name) for name in COLUMNS - IGNORED} | {"source_format"}
    assert Heartbeat.model_fields.keys() - mapped == {"ai_cached_input_tokens"}


class TestRejects:
    def test_a_row_the_server_deleted_is_not_a_heartbeat(self, results):
        assert results[4].reason == "deleted on the server at 2023-11-14T23:00:00.000Z"

    def test_an_unknown_column_is_named(self, results):
        assert results[5].reason == "unknown field: new_server_column"

    def test_an_integer_source_type_is_refused_with_its_new_name(self, results):
        assert results[6].reason.startswith("origin: Input should be a valid string")

    def test_a_row_that_is_not_an_object(self, results):
        assert results[7] == Rejected(7, "row is not a JSON object", None)

    def test_the_ip_address_is_removed_from_the_raw_copy_of_a_reject(self, results):
        for rejected in results[4:7]:
            assert "ip_address" not in rejected.raw
        assert "203.0.113.7" not in json.dumps([r.raw for r in results[4:]])

    def test_the_rest_of_the_raw_row_is_kept(self, results):
        assert results[5].raw["new_server_column"] == "x"
        assert results[5].raw["id"] == 2006

    def test_a_reject_has_a_valid_row_without_the_ip_in_a_valid_row_too(self):
        row = {"time": SECONDS + 0.5, "ip_address": "198.51.100.1", "bogus": 1}
        result = parse_row(0, row)
        assert isinstance(result, Rejected)
        assert result.raw == {"time": SECONDS + 0.5, "bogus": 1}

    def test_deleted_at_null_is_a_live_row(self):
        assert isinstance(parse_row(0, {"time": SECONDS + 0.5, "deleted_at": None}), Heartbeat)

    def test_a_missing_time(self):
        assert parse_row(3, {"id": 1}) == Rejected(3, "time: Field required", {"id": 1})


class TestHeader:
    def test_the_three_values_round_trip(self):
        with open_dump(FIXTURE) as stream:
            assert read_header(stream) == {
                "start_time": "2023-11-14T00:00:00.000+05:30",
                "end_time": "2023-11-14T23:59:59.999+05:30",
                "total_seconds": 90,
            }

    def test_the_header_can_be_read_and_the_rows_after_it_from_a_second_open(self, results):
        with open_dump(FIXTURE) as stream:
            read_header(stream)
        assert read_file(FIXTURE) == results

    def test_values_the_file_does_not_have_are_left_out(self):
        header = read_header(io.BytesIO(b'{"total_seconds": 12, "heartbeats": []}'))
        assert header == {"total_seconds": 12}

    def test_a_header_value_written_after_the_rows_is_not_read(self):
        stream = io.BytesIO(b'{"heartbeats": [], "total_seconds": 12}')
        assert read_header(stream) == {}


class TestStream:
    def test_a_listing_with_no_heartbeats_gives_nothing(self):
        assert list(read(io.BytesIO(b'{"total_seconds": 0, "heartbeats": []}'))) == []

    def test_a_bad_row_does_not_stop_the_rows_after_it(self):
        document = {"heartbeats": [{"time": SECONDS + 0.5}, 7, {"time": SECONDS + 1.5}]}
        results = list(read(io.BytesIO(json.dumps(document).encode())))
        assert [type(r) for r in results] == [Heartbeat, Rejected, Heartbeat]


@pytest.mark.parametrize("wrap", ["gzip", "zip"])
def test_a_wrapped_listing_reads_the_same_as_the_plain_file(tmp_path, results, wrap):
    content = FIXTURE.read_bytes()
    path = tmp_path / "listing"
    if wrap == "gzip":
        path.write_bytes(gzip.compress(content))
    else:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("listing.json", content)
    assert read_file(path) == results
