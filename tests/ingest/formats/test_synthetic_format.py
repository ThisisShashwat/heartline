"""The `synthetic` format is the Hackatime export, read by the same parser, with another name."""

import io
import json

import pytest

from heartline.ingest import detect
from heartline.ingest.formats import hackatime_export, synthetic
from heartline.ingest.rows import Rejected

ROW = {
    "id": 7,
    "time": "2024-01-01T09:00:00+00:00",
    "created_at": "2024-01-01T09:00:01+00:00",
    "entity": "/home/synthetic/a.py",
    "type": "file",
    "category": "coding",
    "project": "synthetic-api",
    "source_type": "direct_entry",
}


def document(*rows) -> io.BytesIO:
    info = {"total_heartbeats": len(rows), "synthetic": {"note": "SYNTHETIC DATA"}}
    return io.BytesIO(json.dumps({"export_info": info, "heartbeats": list(rows)}).encode())


def test_the_names_agree_between_the_reader_and_the_detector():
    assert synthetic.SOURCE_FORMAT == detect.SYNTHETIC
    assert synthetic.MARKER == detect.SYNTHETIC
    assert synthetic.PREFIX == hackatime_export.PREFIX


def test_a_row_is_the_exports_row_with_the_format_named_synthetic():
    (parsed,) = synthetic.read(document(ROW))
    (as_export,) = hackatime_export.read(document(ROW))
    assert parsed.source_format == "synthetic"
    assert as_export.source_format == "hackatime-export"
    assert parsed.model_dump() == as_export.model_dump() | {"source_format": "synthetic"}
    assert (parsed.source_row_id, parsed.origin) == ("7", "direct_entry")


@pytest.mark.parametrize(
    "bad", [{**ROW, "time": "not a time"}, {**ROW, "surprise": 1}, "text", {**ROW, "time": None}]
)
def test_a_row_that_fails_fails_as_it_does_in_an_export(bad):
    (parsed,) = synthetic.read(document(bad))
    (as_export,) = hackatime_export.read(document(bad))
    assert isinstance(parsed, Rejected)
    assert (parsed.index, parsed.reason) == (as_export.index, as_export.reason)


def test_rows_come_in_file_order_with_their_index():
    rows = [{**ROW, "id": n, "time": f"2024-01-01T09:0{n}:00+00:00"} for n in range(3)]
    assert [b.source_row_id for b in synthetic.read(document(*rows))] == ["0", "1", "2"]
