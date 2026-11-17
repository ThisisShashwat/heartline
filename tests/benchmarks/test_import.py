"""A whole import, end to end: 1 million synthetic rows through `import_file` (T012).

Run with `uv run pytest -m slow -s tests/benchmarks/test_import.py`. It prints rows per second for
the first import and for importing the same file again, and asserts only a generous ceiling.
`HEARTLINE_BENCH_IMPORT_ROWS` sets the row count (100,000 is a quick check of about 10 s).
"""

import json
import os
import time

import pytest

from heartline.ingest.runner import import_file
from heartline.store.connect import connect
from heartline.store.migrate import migrate

pytestmark = pytest.mark.slow

ROWS = int(os.environ.get("HEARTLINE_BENCH_IMPORT_ROWS", 1_000_000))
BASE = 1_700_000_000.0
CHUNK = 100_000
USER_AGENT = (
    "wakatime/v2.28.4 (linux-6.1.0-x86_64) go1.24.0 claude-code/2.1.0 claude-code-wakatime/1.0.0"
)


def row(i: int) -> dict:
    """A wakatime-cli row with a time of its own, so none is a duplicate of another."""
    return {
        "time": BASE + i * 0.5,
        "entity": f"/src/file{i % 1000}.py",
        "type": "file",
        "category": "coding",
        "project": "demo",
        "language": "Python",
        "is_write": i % 2 == 0,
        "lineno": i % 300,
        "lines": 340,
        "user_agent": USER_AGENT,
    }


def write_array(path, rows: int) -> None:
    with open(path, "w", encoding="utf-8") as out:
        out.write("[")
        for start in range(0, rows, CHUNK):
            chunk = ",".join(json.dumps(row(i)) for i in range(start, min(start + CHUNK, rows)))
            out.write(("," if start else "") + chunk)
        out.write("]")


def test_import_one_million_rows(tmp_path):
    path = tmp_path / "queue.json"
    start = time.perf_counter()
    write_array(path, ROWS)
    megabytes, seconds = path.stat().st_size / 1e6, time.perf_counter() - start
    print(f"wrote {ROWS:,} rows, {megabytes:,.0f} MB, in {seconds:.1f} s")
    con = connect(tmp_path / "bench.duckdb")
    migrate(con)

    start = time.perf_counter()
    first = import_file(con, path, "bench")
    seconds = time.perf_counter() - start
    print(f"first import: {seconds:.1f} s, {ROWS / seconds:,.0f} rows/s", flush=True)
    assert (first.inserted, first.duplicate, first.rejected) == (ROWS, 0, 0)

    start = time.perf_counter()
    again = import_file(con, path, "bench")
    seconds = time.perf_counter() - start
    print(f"same file again: {seconds:.1f} s, {ROWS / seconds:,.0f} rows/s", flush=True)
    assert (again.inserted, again.duplicate) == (0, ROWS)
    assert seconds < 900
    con.close()
