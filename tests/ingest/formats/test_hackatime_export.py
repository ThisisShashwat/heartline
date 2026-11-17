import gzip
import io
import json
import zipfile
from pathlib import Path

import pytest

from heartline.ingest.container import open_dump
from heartline.ingest.formats.hackatime_export import (
    EXPORT_FIELDS,
    RENAMES,
    SOURCE_FORMAT,
    parse_row,
    read,
)
from heartline.ingest.rows import Rejected
from heartline.model.heartbeat import Heartbeat

FIXTURE = Path(__file__).parents[2] / "fixtures" / "hackatime-export" / "export.json"
SECONDS = 1_700_000_000.0  # 2023-11-14T22:13:20Z


def read_file(path) -> list[Heartbeat | Rejected]:
    with open_dump(path) as stream:
        return list(read(stream))


@pytest.fixture(scope="module")
def results():
    return read_file(FIXTURE)


def heartbeats_of(results) -> list[Heartbeat]:
    return [r for r in results if isinstance(r, Heartbeat)]


def rejects_of(results) -> list[Rejected]:
    return [r for r in results if isinstance(r, Rejected)]


def readable(result) -> dict:
    """A result as plain data for the golden: nulls left out, rejects with their reason and row."""
    if isinstance(result, Heartbeat):
        return result.model_dump(exclude_none=True)
    return {"rejected_row": result.index, "reason": result.reason, "raw": result.raw}


def test_golden_of_the_fixture(results, snapshot):
    assert [readable(r) for r in results] == snapshot


def test_the_fixture_has_five_heartbeats_and_five_rejects(results):
    assert (len(heartbeats_of(results)), len(rejects_of(results))) == (5, 5)


def test_results_come_in_file_order(results):
    assert [r.source_row_id for r in heartbeats_of(results)] == [
        "1001",
        "1002",
        "1003",
        "1004",
        "9007199254740993",
    ]
    assert [r.index for r in rejects_of(results)] == [5, 6, 7, 8, 9]


def test_the_rows_are_all_tagged_with_the_format(results):
    assert {r.source_format for r in heartbeats_of(results)} == {SOURCE_FORMAT}


def test_fields_are_renamed_and_updated_at_is_dropped(results):
    first = heartbeats_of(results)[0]
    assert (first.source_row_id, first.origin) == ("1001", "direct_entry")
    assert not hasattr(first, "updated_at")
    assert first.created_at == SECONDS + 1


def test_a_time_with_an_offset_is_converted_to_epoch_seconds(results):
    utc, shifted, _, _, z_suffix = heartbeats_of(results)
    assert utc.time == SECONDS
    assert shifted.time == SECONDS + 30  # 2023-11-15T03:43:50+05:30
    assert z_suffix.time == SECONDS + 140


def test_a_64_bit_id_is_kept_exactly_as_text(results):
    assert heartbeats_of(results)[4].source_row_id == "9007199254740993"


def test_null_fields_stay_null_and_nothing_is_defaulted(results):
    sparse = heartbeats_of(results)[3]
    assert sparse.category is None
    assert sparse.dependencies is None
    assert sparse.is_write is None


def test_every_export_field_maps_onto_a_model_field():
    mapped = {RENAMES.get(name, name) for name in EXPORT_FIELDS}
    assert mapped <= Heartbeat.model_fields.keys()


def test_the_columns_an_export_cannot_carry():
    """Section 3 says the export has no `project_root_count` and no `ai_cached_input_tokens`."""
    mapped = {RENAMES.get(name, name) for name in EXPORT_FIELDS} | {"source_format", "time"}
    missing = Heartbeat.model_fields.keys() - mapped - {"created_at"}
    assert missing == {"project_root_count", "ai_cached_input_tokens"}


GOOD = {"id": 1, "time": "2023-11-14T22:13:20+00:00", "entity": "/a.py", "type": "file"}


class TestRejects:
    def reject_of(self, **changes) -> Rejected:
        result = parse_row(7, {**GOOD, **changes})
        assert isinstance(result, Rejected)
        return result

    def test_the_good_row_is_valid(self):
        assert isinstance(parse_row(0, GOOD), Heartbeat)

    def test_a_time_without_an_offset(self):
        assert (
            "time: Value error, ISO 8601 time" in self.reject_of(time="2023-11-14T22:13:20").reason
        )

    def test_a_time_that_is_not_a_time(self):
        assert "time: Value error" in self.reject_of(time="yesterday").reason

    def test_a_time_outside_the_sane_band(self):
        assert "is not epoch seconds" in self.reject_of(time="1999-12-31T23:59:59+00:00").reason

    def test_a_missing_time(self):
        row = {key: value for key, value in GOOD.items() if key != "time"}
        result = parse_row(0, row)
        assert isinstance(result, Rejected)
        assert result.reason == "time: Field required"

    def test_a_null_time(self):
        assert self.reject_of(time=None).reason.startswith("time:")

    def test_an_unknown_field_is_named(self):
        assert self.reject_of(brand_new="x").reason == "unknown field: brand_new"

    def test_several_unknown_fields_are_all_named_in_order(self):
        assert self.reject_of(zeta=1, alpha=2).reason == "unknown field: alpha, zeta"

    def test_a_canonical_only_name_is_unknown_to_the_export(self):
        """`source_row_id`, `origin` and `source_format` are ours, the export says `id`."""
        for name in ("source_row_id", "origin", "source_format", "project_root_count"):
            assert self.reject_of(**{name: "x"}).reason == f"unknown field: {name}"

    def test_every_problem_in_the_row_is_listed(self):
        reason = self.reject_of(lineno=2**31, ai_input_tokens=True, time="x").reason
        assert reason.count(";") == 2
        assert "lineno: Input should be less than or equal to 2147483647" in reason
        assert "ai_input_tokens: Value error, expected a number, not a boolean" in reason

    def test_a_reject_keeps_its_index_and_the_row_as_it_was(self):
        result = self.reject_of(time="x")
        assert result.index == 7
        assert result.raw == {**GOOD, "time": "x"}

    @pytest.mark.parametrize("raw", [42, "text", None, [1, 2], 1.5, True])
    def test_a_row_that_is_not_an_object(self, raw):
        assert parse_row(3, raw) == Rejected(3, "row is not a JSON object", raw)


class TestStream:
    def document(self, rows) -> io.BytesIO:
        return io.BytesIO(json.dumps({"export_info": {}, "heartbeats": rows}).encode())

    def test_an_export_with_no_heartbeats_gives_nothing(self):
        assert list(read(self.document([]))) == []

    def test_a_document_without_a_heartbeats_key_gives_nothing(self):
        assert list(read(io.BytesIO(b'{"export_info": {}}'))) == []

    def test_a_bad_row_does_not_stop_the_rows_after_it(self):
        good = {"time": "2023-11-14T22:13:20+00:00"}
        results = list(read(self.document([good, {"nope": 1}, good])))
        assert [type(r) for r in results] == [Heartbeat, Rejected, Heartbeat]


@pytest.mark.parametrize("wrap", ["gzip", "zip"])
def test_a_wrapped_export_reads_the_same_as_the_plain_file(tmp_path, results, wrap):
    content = FIXTURE.read_bytes()
    path = tmp_path / "export"
    if wrap == "gzip":
        path.write_bytes(gzip.compress(content))
    else:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("heartbeats_user_1_20231114_20231114.json", content)
    assert read_file(path) == results
