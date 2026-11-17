"""What restricting the anti-join to the batch's time range saves at 5 million rows (T006b).

Run with `uv run pytest -m slow -s tests/benchmarks/test_prune.py`. End-to-end `insert_batch`
timings move more between runs than this saves, so this times the insert statement alone: the same
staged batch, the SQL with and without the range, interleaved and rolled back so every run sees
the same table. It asserts that both variants insert the same rows and nothing about speed.
"""

import statistics

import pytest

from benchmarks.bulk import BATCH, ROWS, beat, build, timed
from heartline.store.insert import _insert_sql, _stage

pytestmark = pytest.mark.slow

REPETITIONS = 7
RANGE_PREDICATE = "      AND stored.time BETWEEN $time_low AND $time_high\n"


def scenarios():
    """Batches by how much of the stored time range they cover. Row `i` is at BASE + i / 2."""
    half = BATCH // 2
    return {
        "new rows after everything stored": range(ROWS, ROWS + BATCH),
        "duplicates in a narrow range": range(ROWS // 5, ROWS // 5 + BATCH),
        "half duplicates, wide range": [
            *range(ROWS // 3, ROWS // 3 + half),
            *range(ROWS + BATCH, ROWS + BATCH + half),
        ],
    }


def inserted_in_rolled_back_transaction(con, sql, parameters) -> tuple[int, float]:
    con.begin()
    count, seconds = timed(lambda: con.execute(sql, parameters).fetchone()[0])
    con.rollback()
    return count, seconds


def test_time_range_prune(tmp_path):
    con, _ = build(tmp_path / "prune.duckdb", primary_key=False)
    with_range = _insert_sql()
    assert RANGE_PREDICATE in with_range
    without_range = with_range.replace(RANGE_PREDICATE, "")
    for label, indexes in scenarios().items():
        con.execute("DROP TABLE IF EXISTS batch_stage")
        _stage(con, [beat(i).model_dump_json() for i in indexes])
        low, high = con.execute("SELECT min(time), max(time) FROM batch_stage").fetchone()
        base = {"subject": "bench", "import_id": 1}
        variants = {
            "no range": (without_range, base),
            "with range": (with_range, base | {"time_low": low, "time_high": high}),
        }
        seconds = {name: [] for name in variants}
        counts = {}
        for _ in range(REPETITIONS):
            for name, (sql, parameters) in variants.items():
                counts[name], took = inserted_in_rolled_back_transaction(con, sql, parameters)
                seconds[name].append(took)
        assert counts["no range"] == counts["with range"]
        print(f"--- {label}: {counts['with range']:,} of {BATCH:,} inserted", flush=True)
        for name, took in seconds.items():
            print(
                f"  {name:10s} min {min(took):.3f} s, median {statistics.median(took):.3f} s",
                flush=True,
            )
    con.close()
