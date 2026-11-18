import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from heartline.store.imports import (
    create_import,
    finish_import,
    record_rejects,
    sha256_of_file,
)


def import_row(con, import_id, columns):
    return con.execute(f"SELECT {columns} FROM imports WHERE id = ?", [import_id]).fetchone()


def test_create_import_returns_increasing_ids(migrated):
    assert create_import(migrated, "me", "hackatime-export") == 1
    assert create_import(migrated, "me", "wakatime-dump") == 2


def test_create_import_stores_what_it_was_given_with_zero_counts(migrated):
    import_id = create_import(migrated, "run-7", "wakatime-dump", "dump.json.gz", "ab" * 32)
    columns = "subject, source_format, file_name, file_sha256, rows_read, rows_inserted, meta"
    assert import_row(migrated, import_id, columns) == (
        "run-7",
        "wakatime-dump",
        "dump.json.gz",
        "ab" * 32,
        0,
        0,
        None,
    )


def test_create_import_stamps_the_time(migrated):
    import_id = create_import(migrated, "me", "x")
    (stamped,) = import_row(migrated, import_id, "imported_at")
    assert abs(datetime.now(UTC).replace(tzinfo=None) - stamped) < timedelta(minutes=1)


def test_the_file_name_and_hash_are_optional(migrated):
    import_id = create_import(migrated, "me", "claude-predicted")
    assert import_row(migrated, import_id, "file_name, file_sha256") == (None, None)


def test_finish_import_records_counts_and_derives_rows_read(migrated, import_id):
    finish_import(migrated, import_id, inserted=7, duplicate=2, rejected=1)
    columns = "rows_read, rows_inserted, rows_duplicate, rows_rejected"
    assert import_row(migrated, import_id, columns) == (10, 7, 2, 1)


def test_finish_import_stores_meta_as_json(migrated, import_id):
    meta = {"total_seconds": 3600, "start_time": "2026-01-01T00:00:00Z"}
    finish_import(migrated, import_id, 1, 0, 0, meta)
    (stored,) = import_row(migrated, import_id, "meta")
    assert json.loads(stored) == meta
    assert import_row(migrated, import_id, "meta->>'$.total_seconds'") == ("3600",)


def test_finish_import_leaves_other_imports_alone(migrated, import_id):
    other = create_import(migrated, "me", "x")
    finish_import(migrated, import_id, 5, 0, 0)
    assert import_row(migrated, other, "rows_read") == (0,)


def test_reject_is_stored_with_its_reason_and_raw_row(migrated, import_id):
    raw = {"time": "2023-11-14T22:13:20", "entity": "/a.py", "lineno": None}
    record_rejects(migrated, import_id, [(12, "ISO 8601 time has no UTC offset", raw)])
    row = migrated.execute("SELECT import_id, row_index, error, raw FROM rejects").fetchone()
    assert row[:3] == (import_id, 12, "ISO 8601 time has no UTC offset")
    assert json.loads(row[3]) == raw


def test_rejects_keep_every_row_and_their_order(migrated, import_id):
    record_rejects(
        migrated, import_id, [(index, f"bad {index}", {"n": index}) for index in (3, 8, 9)]
    )
    rows = migrated.execute("SELECT row_index, error FROM rejects ORDER BY row_index").fetchall()
    assert rows == [(3, "bad 3"), (8, "bad 8"), (9, "bad 9")]


def test_a_reject_survives_raw_values_json_cannot_hold(migrated, import_id):
    raw = {"price": Decimal("1.5"), "nul": "a\x00b", "text": "é\U0001f600"}
    record_rejects(migrated, import_id, [(0, "odd", raw)])
    (stored,) = migrated.execute("SELECT raw FROM rejects").fetchone()
    assert json.loads(stored) == {"price": "1.5", "nul": "a\x00b", "text": "é\U0001f600"}


def test_a_reject_can_hold_a_row_that_is_not_an_object(migrated, import_id):
    record_rejects(migrated, import_id, [(0, "row is not an object", [1, 2, 3])])
    (stored,) = migrated.execute("SELECT raw FROM rejects").fetchone()
    assert json.loads(stored) == [1, 2, 3]


AWKWARD = [
    (0, "plain", {"time": "x", "entity": "/a.py", "lineno": None}),
    (1, "decimal, nul and unicode", {"price": Decimal("1.5"), "nul": "a\x00b", "t": "é\U0001f600"}),
    (2, "not an object", [1, 2, 3]),
    (3, "a scalar", "hb-0009"),
    (4, "null row", None),
]


def stored_rejects(con, import_id):
    rows = con.execute(
        "SELECT row_index, error, raw FROM rejects WHERE import_id = ? ORDER BY row_index",
        [import_id],
    ).fetchall()
    return [(index, error, json.loads(raw)) for index, error, raw in rows]


def test_every_kind_of_raw_row_is_stored_as_json_that_reads_back(migrated, import_id):
    record_rejects(migrated, import_id, AWKWARD)
    assert stored_rejects(migrated, import_id) == [
        (0, "plain", {"time": "x", "entity": "/a.py", "lineno": None}),
        (1, "decimal, nul and unicode", {"price": "1.5", "nul": "a\x00b", "t": "é\U0001f600"}),
        (2, "not an object", [1, 2, 3]),
        (3, "a scalar", "hb-0009"),
        (4, "null row", None),
    ]


def test_batched_rejects_with_nothing_to_store_do_nothing(migrated, import_id):
    record_rejects(migrated, import_id, [])
    assert migrated.execute("SELECT count(*) FROM rejects").fetchone() == (0,)


def test_batched_rejects_can_come_from_a_generator(migrated, import_id):
    record_rejects(migrated, import_id, ((i, f"bad {i}", {"n": i}) for i in range(3)))
    assert [row[:2] for row in stored_rejects(migrated, import_id)] == [
        (0, "bad 0"),
        (1, "bad 1"),
        (2, "bad 2"),
    ]


def test_batched_rejects_belong_to_their_import_only(migrated, import_id):
    other = create_import(migrated, "me", "x")
    record_rejects(migrated, import_id, [(0, "a", {})])
    record_rejects(migrated, other, [(0, "b", {}), (1, "c", {})])
    assert len(stored_rejects(migrated, import_id)) == 1
    assert len(stored_rejects(migrated, other)) == 2


def test_fifty_thousand_batched_rejects_are_fast_enough(migrated, import_id):
    rows = [(i, "bad", {"i": i, "entity": "/a.py"}) for i in range(50_000)]
    start = time.perf_counter()
    record_rejects(migrated, import_id, rows)
    assert time.perf_counter() - start < 10
    assert migrated.execute("SELECT count(*) FROM rejects").fetchone() == (50_000,)


def test_sha256_of_a_known_string(tmp_path):
    path = tmp_path / "abc.bin"
    path.write_bytes(b"abc")
    expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert sha256_of_file(path) == expected


def test_sha256_of_an_empty_file(tmp_path):
    path = tmp_path / "empty.bin"
    path.write_bytes(b"")
    assert sha256_of_file(path) == hashlib.sha256(b"").hexdigest()


def test_sha256_of_a_file_larger_than_one_read(tmp_path):
    data = bytes(range(256)) * 20_000
    path = tmp_path / "big.bin"
    path.write_bytes(data)
    assert sha256_of_file(path) == hashlib.sha256(data).hexdigest()
