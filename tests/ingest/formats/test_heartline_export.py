"""heartline's own export, read back (the JSON array and, below, the Parquet table).

A row of `privacy export` keeps the `source_format` it was read from, drops the columns the store
assigns (`seq`, `import_id`, `subject`, `dedupe_key`) and is rejected by name for any column that
is not a heartbeat column.
"""

import io
import json

import pytest

from heartline.ingest.formats import heartline_export as reader
from heartline.ingest.rows import Rejected
from heartline.model.heartbeat import Heartbeat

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
