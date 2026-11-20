"""`import_file` on files that are cut, spoiled or made of anything (docs/robustness.md).

Whatever the file holds, an import ends in a summary or in one of the errors it documents, and
every row it read is accounted for (`check_import`). The fixtures are cut at every byte offset
by `test_the_readers_see_every_cut`, which needs no database and so is cheap, and by the imports
themselves at a stride that always includes both ends of the file. The same imports at every
offset are the `slow` test. The reader never raises on rows of any shape, and the runner never
loses one.
"""

import gzip
import io
import json
import zipfile

import pytest
from hypothesis import given
from hypothesis import strategies as st

from budget import stride
from heartline.ingest.detect import detect_format
from heartline.ingest.formats import wakatime_dump
from heartline.ingest.rows import Rejected
from heartline.ingest.runner import IMPORT_ERRORS, READERS
from heartline.model.heartbeat import Heartbeat
from robustness.imports import check_import
from robustness.sources import FINITE_JSON

EDGE = 24  # the offsets at each end of a file that are always tried
STRIDE = stride(37)  # and every this many between them (budget.py: 37 under `ci`, 148 by default)

CONTAINERS = ["plain", "gzip", "zip"]


def wrapped(kind: str, data: bytes) -> bytes:
    if kind == "gzip":
        return gzip.compress(data)
    if kind == "zip":
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("export.json", data)
        return buffer.getvalue()
    return data


def cases(sources):
    """Each source in each container it can have, as (name, container, bytes)."""
    for name, data in sources.items():
        for kind in CONTAINERS if name != "parquet" else ["plain"]:
            yield name, kind, wrapped(kind, data)


def cut_points(size: int, stride: int) -> list[int]:
    return sorted(
        {*range(0, size + 1, stride), *range(EDGE), *range(max(0, size - EDGE), size + 1)}
    )


def import_cuts(con, folder, blob: bytes, stride: int) -> set[str]:
    path = folder / "cut.bin"
    ended = set()
    for cut in cut_points(len(blob), stride):
        path.write_bytes(blob[:cut])
        ended.add(check_import(con, path))
    return ended


def test_the_imports_of_every_source_cut_along_the_file_account_for_every_row(
    sources, database, tmp_path
):
    for name, kind, blob in cases(sources):
        ended = import_cuts(database, tmp_path, blob, STRIDE)
        assert "summary" in ended, (name, kind)  # the whole file is one of the cuts
        assert ended - {"summary"}, (name, kind)  # and a cut one is an error


@pytest.mark.slow
def test_the_imports_of_every_source_cut_at_every_byte_account_for_every_row(
    sources, database, tmp_path
):
    for _name, _kind, blob in cases(sources):
        import_cuts(database, tmp_path, blob, 1)


def import_flips(con, folder, blob: bytes, stride: int) -> None:
    """Import the file with every `stride`th byte inverted, one byte at a time."""
    path = folder / "flipped.parquet"
    for position in range(0, len(blob), stride):
        changed = bytearray(blob)
        changed[position] ^= 0xFF
        path.write_bytes(bytes(changed))
        check_import(con, path)


def test_a_parquet_export_with_a_byte_inverted_along_the_file_is_accounted_for(
    sources, database, tmp_path
):
    import_flips(database, tmp_path, sources["parquet"], stride(53))  # about 100 ms an import


@pytest.mark.slow
def test_a_parquet_export_with_each_byte_inverted_in_turn_is_accounted_for(
    sources, database, tmp_path
):
    import_flips(database, tmp_path, sources["parquet"], 1)


def read_everything(reader, data: bytes):
    """Everything a reader makes of the bytes, with the user agent lookup it may be given."""
    stream = io.BytesIO(data)
    results = reader.read(stream, {}) if reader is wakatime_dump else reader.read(stream)
    return list(results)


def test_the_readers_see_every_cut(sources):
    """Each JSON source cut at every byte offset, with no container and no database: detection
    gives a format name or None, and the reader gives rows and then, if it gives anything else, a
    documented error."""
    for name, data in sources.items():
        if name == "parquet":
            continue
        for cut in range(len(data) + 1):
            part = data[:cut]
            assert detect_format(io.BytesIO(part)) in {*READERS, None}
            try:
                results = read_everything(READERS[name], part)
            except IMPORT_ERRORS:
                continue
            assert all(isinstance(item, Heartbeat | Rejected) for item in results)


def spoiled(data: bytes, edits: list[tuple[int, int]], cut: int | None) -> bytes:
    changed = bytearray(data)
    for position, value in edits:
        changed[position % len(changed)] = value
    return bytes(changed if cut is None else changed[: cut % (len(changed) + 1)])


@given(
    name=st.sampled_from(
        [
            "hackatime-export",
            "hackatime-api",
            "wakatime-dump",
            "wakatime-cli-json",
            "synthetic",
            "heartline-export",
            "parquet",
        ]
    ),
    edits=st.lists(st.tuples(st.integers(0, 10**6), st.integers(0, 255)), min_size=1, max_size=4),
    cut=st.none() | st.integers(0, 10**6),
)
def test_a_fixture_with_bytes_changed_is_a_summary_or_a_documented_error(
    sources, database, tmp_path_factory, name, edits, cut
):
    path = tmp_path_factory.getbasetemp() / "spoiled.json"
    path.write_bytes(spoiled(sources[name], edits, cut))
    check_import(database, path)


def document(source_format: str, rows: list) -> bytes:
    """`rows` in the file layout of the format, as a JSON document."""
    layouts = {
        "hackatime-export": {"export_info": {"total_heartbeats": len(rows)}, "heartbeats": rows},
        "hackatime-api": {
            "start_time": 0,
            "end_time": 1,
            "total_seconds": 0,
            "heartbeats": rows,
        },
        "wakatime-dump": {"days": [{"date": "2023-11-14", "heartbeats": rows}]},
        "wakatime-cli-json": rows,
        "heartline-export": rows,
    }
    return json.dumps(layouts[source_format], allow_nan=False).encode()


@pytest.mark.parametrize("number", [2**63, -(2**63), 10**30])
def test_an_integer_beyond_64_bits_is_a_documented_error_and_stores_nothing(
    database, tmp_path, number
):
    """JSON allows any integer and ijson's C parser stops at 2**63 - 1 ("integer overflow"). No
    export has one (ids and counts fit), so the file is refused whole, with the parser's error."""
    path = tmp_path / "big.json"
    path.write_bytes(b"[" + str(number).encode() + b"]")
    assert check_import(database, path, format="wakatime-cli-json") == "IncompleteJSONError"


@given(
    source_format=st.sampled_from(
        [
            "hackatime-export",
            "hackatime-api",
            "wakatime-dump",
            "wakatime-cli-json",
            "heartline-export",
        ]
    ),
    rows=st.lists(FINITE_JSON, max_size=6),
    batch_size=st.integers(1, 4),
)
def test_a_file_of_rows_of_any_shape_is_accounted_for_row_by_row(
    database, tmp_path_factory, source_format, rows, batch_size
):
    path = tmp_path_factory.getbasetemp() / "rows.json"
    path.write_bytes(document(source_format, rows))
    assert check_import(database, path, batch_size) == "summary"
