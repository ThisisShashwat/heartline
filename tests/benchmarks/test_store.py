"""Dedupe insert at 5 million rows: the anti-join design against a primary key (architecture.md 5).

Run with `uv run pytest -m slow -s tests/benchmarks/test_store.py`. The tests print their numbers
and assert only generous ceilings, so they guard against a collapse and not against noise.
"""

import os
import time

import pytest

from factories import heartbeat
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import KEY_COLUMNS, BatchResult, _key_part, insert_batch
from heartline.store.migrate import migrate

pytestmark = pytest.mark.slow

ROWS = int(os.environ.get("HEARTLINE_BENCH_ROWS", 5_000_000))
BATCH = 50_000
BASE = 1_700_000_000.0
GENERATED = ("time", "entity", "type", "category", "project", "language", "is_write", "lineno")


def beat(i: int):
    """The Python twin of row `i` built by `bulk_insert`, so its dedupe key matches."""
    return heartbeat(
        time=BASE + i * 0.5,
        entity=f"/src/file{i % 1000}.py",
        type="file",
        category="coding",
        project="demo",
        language="Python",
        is_write=i % 2 == 0,
        lineno=i % 300,
    )


CHUNK = 500_000


def bulk_insert(con, start: int, stop: int) -> None:
    """Rows `start` to `stop`. Times rise with `i`, so each chunk is already in time order."""
    parts = ", ".join(_key_part(c) if c in GENERATED else "NULL" for c in KEY_COLUMNS)
    names = ", ".join(GENERATED)
    con.execute(f"""
        INSERT INTO heartbeats (seq, subject, import_id, dedupe_key, source_format, {names})
        SELECT nextval('seq'), 'bench', 1, dedupe_key([CAST('bench' AS VARCHAR), {parts}]),
               'hackatime-export', {names}
        FROM (
            SELECT {BASE} + i * 0.5 AS time,
                   '/src/file' || (i % 1000) || '.py' AS entity,
                   'file' AS type, 'coding' AS category, 'demo' AS project, 'Python' AS language,
                   i % 2 = 0 AS is_write, (i % 300)::INTEGER AS lineno
            FROM range({start}, {stop}) t(i)
        )
    """)


def timed(fn):
    start = time.perf_counter()
    result = fn()
    return result, time.perf_counter() - start


def build(path, primary_key: bool):
    con = connect(path)
    migrate(con)
    if primary_key:
        con.execute("ALTER TABLE heartbeats ADD PRIMARY KEY (subject, dedupe_key)")
    seconds = 0.0
    for start in range(0, ROWS, CHUNK):
        _, took = timed(lambda start=start: bulk_insert(con, start, min(start + CHUNK, ROWS)))
        seconds += took
        print(f"  built {min(start + CHUNK, ROWS):,} rows, chunk took {took:.1f} s", flush=True)
    _, took = timed(lambda: con.execute("CHECKPOINT"))
    return con, seconds + took


def report(label, seconds, rows):
    print(f"{label}: {seconds:.2f} s ({rows / seconds:,.0f} rows/s)", flush=True)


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
