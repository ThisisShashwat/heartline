"""Dedupe insert at 5 million rows: the anti-join design against a primary key (architecture.md 5).

Run with `uv run pytest -m slow -s tests/benchmarks/test_store.py`. The tests print their numbers
and assert only generous ceilings, so they guard against a collapse and not against noise.
"""

import os

import pytest

from benchmarks.bulk import BATCH, ROWS, beat, build, report, timed
from heartline.store.imports import create_import
from heartline.store.insert import BatchResult, insert_batch

pytestmark = pytest.mark.slow


@pytest.mark.parametrize("primary_key", [False, True], ids=["anti-join only", "primary key"])
def test_insert_into_five_million_rows(tmp_path, primary_key):
    path = tmp_path / "bench.duckdb"
    con, build_seconds = build(path, primary_key)
    report(f"[{primary_key=}] bulk build of {ROWS:,} rows", build_seconds, ROWS)
    print(f"[{primary_key=}] file size: {os.path.getsize(path) / 1e6:,.0f} MB", flush=True)
    import_id = create_import(con, "bench", "hackatime-export")

    sample = [beat(i) for i in range(ROWS // 2, ROWS // 2 + 1_000)]
    assert insert_batch(con, import_id, "bench", sample) == BatchResult(0, 1_000), (
        "the SQL-built key and the Python-built key disagree"
    )

    new = [beat(i) for i in range(ROWS, ROWS + BATCH)]
    result, seconds = timed(lambda: insert_batch(con, import_id, "bench", new))
    assert result == BatchResult(BATCH, 0)
    report(f"[{primary_key=}] {BATCH:,} new rows", seconds, BATCH)

    existing = [beat(i) for i in range(ROWS // 5, ROWS // 5 + BATCH)]
    result, seconds = timed(lambda: insert_batch(con, import_id, "bench", existing))
    assert result == BatchResult(0, BATCH)
    report(f"[{primary_key=}] {BATCH:,} duplicate rows", seconds, BATCH)

    half = BATCH // 2
    mixed = [beat(i) for i in range(ROWS // 3, ROWS // 3 + half)]
    mixed += [beat(i) for i in range(ROWS + BATCH, ROWS + BATCH + half)]
    result, seconds = timed(lambda: insert_batch(con, import_id, "bench", mixed))
    assert result == BatchResult(half, half)
    report(f"[{primary_key=}] {BATCH:,} rows, half duplicates", seconds, BATCH)
    assert seconds < 120
    con.close()
