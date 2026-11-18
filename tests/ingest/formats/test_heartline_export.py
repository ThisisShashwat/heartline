"""heartline's own export, read back (the JSON array and, below, the Parquet table).

A row of `privacy export` keeps the `source_format` it was read from, drops the columns the store
assigns (`seq`, `import_id`, `subject`, `dedupe_key`) and is rejected by name for any column that
is not a heartbeat column.
"""

import io
import json
import tempfile
from contextlib import closing
from pathlib import Path

import duckdb
import pytest
from hypothesis import given
from hypothesis import strategies as st

from factories import heartbeat
from heartline.ingest.formats import heartline_export as reader
from heartline.ingest.rows import Rejected
from heartline.model.heartbeat import Heartbeat
from heartline.privacy.export import REPORT_SUFFIX, Redaction, export_heartbeats
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

# The first row of `heartline privacy export` on a generated `prompted` subject (run 019), with
# the file's own key order. Every value here is synthetic.
ROW = {
    "seq": 1,
    "subject": "subject-13bf8cedf2294e43",
    "import_id": 1,
    "source_format": "synthetic",
    "time": 1704116694.0,
    "created_at": 1704116695.0,
    "origin": "direct_entry",
    "entity": "~/seg-4c80844c8ce97c18/seg-09809375d99b2e63/seg-f4531d308fa1dd66.py",
    "type": "file",
    "category": "ai coding",
    "project": "proj-f062172ab8134a1f",
    "branch": "main",
    "language": "Python",
    "editor": "claude-code",
    "operating_system": "linux",
    "machine": "mach-c572b75628fcbb9b",
    "user_agent": "wakatime/v2.28.4 (linux-x86_64) claude-code/2.1.0 claude-code-wakatime/1.0.0",
    "is_write": False,
    "lineno": None,
    "lines": 303,
    "cursorpos": None,
    "line_additions": None,
    "line_deletions": None,
    "project_root_count": None,
    "dependencies": ["dep-a3a6071c23eef434", "dep-97c0d42055c6c823"],
    "ai_model": "opus/4-5",
    "ai_session": "sess-eb1d28925e85d977",
    "ai_subscription_plan": None,
    "ai_input_tokens": 12151,
    "ai_output_tokens": 2354,
    "ai_cached_input_tokens": None,
    "ai_prompt_length": 112,
    "ai_line_changes": None,
    "human_line_changes": None,
}
STORE_ONLY = {"seq", "subject", "import_id", "dedupe_key"}


def array(*rows) -> io.BytesIO:
    return io.BytesIO(json.dumps(list(rows)).encode())


def test_the_accepted_columns_are_the_heartbeat_columns_and_the_stores():
    assert frozenset(Heartbeat.model_fields) | STORE_ONLY == reader.ACCEPTED
    assert STORE_ONLY == reader.STORE_COLUMNS


def test_a_row_is_the_heartbeat_it_was():
    parsed = reader.parse_row(0, ROW)
    assert isinstance(parsed, Heartbeat)
    expected = {key: value for key, value in ROW.items() if key not in STORE_ONLY}
    assert parsed.model_dump() == {"source_row_id": None, **expected}


@pytest.mark.parametrize("original", ["hackatime-export", "wakatime-cli-json", "claude-predicted"])
def test_a_row_keeps_the_format_it_was_read_from(original):
    assert reader.parse_row(0, {**ROW, "source_format": original}).source_format == original


def test_the_stores_columns_are_dropped_and_not_trusted():
    parsed = reader.parse_row(0, {**ROW, "dedupe_key": "abc", "seq": 99, "import_id": 7})
    assert isinstance(parsed, Heartbeat)
    assert not hasattr(parsed, "dedupe_key")
    assert not hasattr(parsed, "seq")
    assert not hasattr(parsed, "subject")


def test_a_raw_export_keeps_its_source_row_id_as_text():
    assert reader.parse_row(0, {**ROW, "source_row_id": 7}).source_row_id == "7"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"surprise": 1}, "unknown field: surprise"),
        ({"time": "not a time"}, "time:"),
        ({"time": None}, "time:"),
        ({"source_format": None}, "source_format: an export names the format"),
        ({"source_format": ""}, "source_format: an export names the format"),
        ({"source_format": 5}, "source_format: an export names the format"),
        ({"lines": "many"}, "lines:"),
    ],
)
def test_a_row_that_is_not_a_heartbeat_is_rejected_with_the_reason(changes, reason):
    raw = {**ROW, **changes}
    parsed = reader.parse_row(4, raw)
    assert isinstance(parsed, Rejected)
    assert (parsed.index, parsed.raw) == (4, raw)
    assert reason in parsed.reason


def test_a_row_with_no_source_format_at_all_is_rejected():
    raw = {key: value for key, value in ROW.items() if key != "source_format"}
    parsed = reader.parse_row(0, raw)
    assert isinstance(parsed, Rejected)
    assert "source_format" in parsed.reason


@pytest.mark.parametrize("raw", ["text", 5, None, ["time"]])
def test_a_row_that_is_not_an_object_is_rejected(raw):
    assert reader.parse_row(0, raw) == Rejected(0, "row is not a JSON object", raw)


def test_the_json_array_is_read_in_order_with_the_index_of_each_row():
    rows = [{**ROW, "time": 1704116694.0 + n} for n in range(3)]
    parsed = list(reader.read(array(rows[0], {**rows[1], "surprise": 1}, rows[2])))
    assert [type(p).__name__ for p in parsed] == ["Heartbeat", "Rejected", "Heartbeat"]
    assert [p.time for p in parsed if isinstance(p, Heartbeat)] == [1704116694.0, 1704116696.0]
    assert parsed[1].index == 1


# ---- Parquet ---------------------------------------------------------------------------------


def write_parquet(path: Path, select: str, *parameters) -> Path:
    with closing(duckdb.connect()) as con:
        con.execute(f"COPY ({select}) TO '{path.as_posix()}' (FORMAT PARQUET)", list(parameters))
    return path


def stored_export(directory: Path, rows, redaction=None) -> Path:
    """`privacy export` of `rows` stored under the subject `me`, as `out.parquet`."""
    with closing(duckdb.connect()) as con:
        migrate(con)
        insert_batch(con, create_import(con, "me", "hackatime-export"), "me", rows)
        path = directory / "out.parquet"
        export_heartbeats(con, "me", path, redaction)
    return path


def stored_rows(count: int = 4):
    return [
        heartbeat(
            time=1704116694.123456 + 61 * n,
            entity=f"/src/f{n}.py",
            project="alpha",
            category="ai coding" if n % 2 else "coding",
            dependencies=["x", "y"] if n else None,
            ai_prompt_length=40 if n == 1 else None,
            is_write=bool(n % 2),
            source_row_id=str(n),
        )
        for n in range(count)
    ]


def test_a_raw_export_reads_back_as_the_heartbeats_that_were_stored(tmp_path):
    rows = stored_rows()
    parsed = list(reader.read_parquet(stored_export(tmp_path, rows)))
    assert [p.model_dump() for p in parsed] == [row.model_dump() for row in rows]


def test_a_redacted_export_reads_back_with_its_times_and_formats_and_no_source_row_id(tmp_path):
    rows = stored_rows()
    path = stored_export(tmp_path, rows, Redaction(bytes(range(32))))
    parsed = list(reader.read_parquet(path))
    assert [p.time for p in parsed] == [row.time for row in rows]
    assert {p.source_format for p in parsed} == {rows[0].source_format}
    assert {p.source_row_id for p in parsed} == {None}
    assert all(p.entity != row.entity for p, row in zip(parsed, rows, strict=True))


@given(st.lists(st.floats(1e9, 1.99e9, allow_nan=False), min_size=1, max_size=20))
def test_a_time_comes_back_to_the_last_bit(times):
    with tempfile.TemporaryDirectory() as folder:
        path = write_parquet(
            Path(folder) / "t.parquet",
            "SELECT unnest(?::DOUBLE[]) AS time, 'x' AS source_format",
            times,
        )
        assert [p.time for p in reader.read_parquet(path)] == times


def test_rows_are_read_in_batches_and_indexed_across_them(tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "FETCH_ROWS", 7)
    path = write_parquet(
        tmp_path / "t.parquet",
        "SELECT 1704116694.0 + range AS time, "
        "CASE WHEN range = 9 THEN NULL ELSE 'x' END AS source_format FROM range(20)",
    )
    parsed = list(reader.read_parquet(path))  # batches of 7, 7 and 6 rows
    assert [p.index for p in parsed if isinstance(p, Rejected)] == [9]
    assert [p.time for p in parsed if isinstance(p, Heartbeat)] == [
        1704116694.0 + n for n in range(20) if n != 9
    ]


def test_a_column_that_is_not_a_heartbeat_column_rejects_the_row_by_name(tmp_path):
    path = write_parquet(
        tmp_path / "t.parquet",
        "SELECT 1704116694.5 AS time, 'x' AS source_format, 'v' AS extra",
    )
    (parsed,) = reader.read_parquet(path)
    assert isinstance(parsed, Rejected)
    assert "unknown field: extra" in parsed.reason


def test_a_value_a_heartbeat_cannot_hold_is_rejected_and_its_raw_row_can_be_stored(tmp_path):
    path = write_parquet(
        tmp_path / "t.parquet",
        "SELECT TIMESTAMP '2024-01-01 09:00:00' AS time, 'x' AS source_format",
    )
    (parsed,) = reader.read_parquet(path)
    assert isinstance(parsed, Rejected)
    assert json.loads(json.dumps(parsed.raw))["time"] == "2024-01-01 09:00:00"


def test_a_parquet_file_without_the_columns_every_export_has_is_refused(tmp_path):
    path = write_parquet(tmp_path / "t.parquet", "SELECT 1 AS a")
    with pytest.raises(reader.ExportFileError, match="no column time, source_format"):
        list(reader.read_parquet(path))


def test_a_file_that_only_starts_like_parquet_is_refused_with_a_reason(tmp_path):
    path = tmp_path / "t.parquet"
    path.write_bytes(b"PAR1 and then nothing a reader could use")
    with pytest.raises(reader.ExportFileError, match=r"t\.parquet cannot be read as Parquet"):
        list(reader.read_parquet(path))
    with pytest.raises(reader.ExportFileError, match="cannot be read as Parquet"):
        reader.parquet_time_range(path)


def test_the_time_range_is_the_earliest_and_latest_time(tmp_path):
    path = write_parquet(
        tmp_path / "t.parquet",
        "SELECT unnest([1704116700.5, 1704116694.0, 1704116699.0]) AS time, 'x' AS source_format",
    )
    assert reader.parquet_time_range(path) == (1704116694.0, 1704116700.5)
    empty = write_parquet(
        tmp_path / "e.parquet", "SELECT 1.0 AS time, 'x' AS source_format WHERE false"
    )
    assert reader.parquet_time_range(empty) is None


def test_parquet_is_told_by_its_first_bytes(tmp_path):
    parquet = write_parquet(tmp_path / "t.parquet", "SELECT 1.0 AS time")
    text = tmp_path / "t.json"
    text.write_text("[]")
    assert reader.is_parquet(parquet) is True
    assert reader.is_parquet(text) is False


# ---- The report beside a file ----------------------------------------------------------------


def test_the_report_suffix_is_the_one_the_export_writes():
    assert reader.REPORT_SUFFIX == REPORT_SUFFIX


def test_the_report_of_an_export_is_kept_without_its_per_column_detail(tmp_path):
    path = stored_export(tmp_path, stored_rows(), Redaction(bytes(range(32))))
    meta = reader.read_meta(path)["export_report"]
    assert meta["redacted"] is True
    assert meta["rows"] == 4
    assert meta["kind"] == "heartbeats"
    assert meta["salt_id"]
    assert not {"columns", "scan", "dropped"} & meta.keys()


def test_no_report_is_no_meta(tmp_path):
    path = write_parquet(tmp_path / "t.parquet", "SELECT 1.0 AS time")
    assert reader.read_meta(path) == {}


@pytest.mark.parametrize("text", ["not json", "[1, 2]", "\xff"])
def test_a_report_that_cannot_be_read_is_noted_and_does_not_stop_the_import(tmp_path, text):
    path = write_parquet(tmp_path / "t.parquet", "SELECT 1.0 AS time")
    (tmp_path / ("t.parquet" + reader.REPORT_SUFFIX)).write_text(text, encoding="latin-1")
    assert "t.parquet.report.json" in reader.read_meta(path)["export_report_error"]


def test_a_report_of_features_is_refused(tmp_path):
    path = write_parquet(tmp_path / "t.parquet", "SELECT 1.0 AS time")
    report = tmp_path / ("t.parquet" + reader.REPORT_SUFFIX)
    report.write_text(json.dumps({"kind": "features", "rows": 3}))
    with pytest.raises(reader.ExportFileError, match="features export, not heartbeats"):
        reader.read_meta(path)
    report.write_text(json.dumps({"rows": 3}))  # no kind: written before the key existed
    assert reader.read_meta(path) == {"export_report": {"rows": 3}}
