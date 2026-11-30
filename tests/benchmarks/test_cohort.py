"""The cohort table at scale (T083): how long `build_cohort_table` takes for many small subjects and
for a few big ones, and how much memory it uses.

Run with `uv run pytest -m slow -s tests/benchmarks/test_cohort.py`. Two cohorts are built into
`HOME` from the three shapes of `shapes.py` in turn (human, autonomous, prompted), once each (a
database that holds its subjects already is reused):

- `wide`: 200 subjects of 5,000 heartbeats, a million rows
- `deep`: 20 subjects of 500,000 heartbeats, ten million rows

and the table is built three ways: with every feature (what `heartline cohort table` does), with
none (what `GET /api/cohort` does) and the flag evidence table (`GET /api/cohort/flags`). The
results go to the same `results.jsonl` as the 10 million row pass.

Settings, in the environment like `test_pass_10m.py`'s:

- `HEARTLINE_BENCH_COHORT`: comma separated, from `wide` and `deep` (both)
- `HEARTLINE_BENCH_COHORT_SCALE`: a share of each subject's rows (1; 0.01 is a quick check)
- `HEARTLINE_BENCH_WORKERS`: comma separated numbers of subjects read at once (`1,4`; T083a)
- `HEARTLINE_BENCH_RUNS`: runs per stage (1: a stage of this size takes minutes)
- `HEARTLINE_BENCH_DIR`, `HEARTLINE_BENCH_MEMORY` and `HEARTLINE_BENCH_TEMP`: as there
"""

import os
from functools import partial
from pathlib import Path
from time import perf_counter

import pytest

from benchmarks.measure import disk_free_gb, record, run_stage
from benchmarks.shapes import CHUNK, SHAPES, insert_sql
from heartline.cohort.evidence import build_evidence_table
from heartline.cohort.table import build_cohort_table
from heartline.durations.base import EngineParams
from heartline.store.connect import connect
from heartline.store.imports import create_import, finish_import
from heartline.store.migrate import migrate

pytestmark = pytest.mark.slow

SCALE = float(os.environ.get("HEARTLINE_BENCH_COHORT_SCALE", 1))
CASES = {"wide": (200, int(5_000 * SCALE)), "deep": (20, int(500_000 * SCALE))}
RUNS = int(os.environ.get("HEARTLINE_BENCH_RUNS", 1))
MEMORY = os.environ.get("HEARTLINE_BENCH_MEMORY", "6GB")
TEMP = os.environ.get("HEARTLINE_BENCH_TEMP", "5GB")
HOME = Path(os.environ.get("HEARTLINE_BENCH_DIR", Path(__file__).parents[2] / "data" / "bench"))
SINK = HOME / "results.jsonl"
NAMES = os.environ.get("HEARTLINE_BENCH_COHORT", ",".join(CASES)).split(",")
WORKERS = [int(n) for n in os.environ.get("HEARTLINE_BENCH_WORKERS", "1,4").split(",")]
PARAMS = EngineParams()
PROFILES = tuple(SHAPES)


def profile(n: int) -> str:
    """The shape of subject `n`: the three in turn."""
    return PROFILES[n % len(PROFILES)]


def limit(con) -> None:
    """Keep a stage inside the memory and the spill space this run allows."""
    con.execute(f"SET memory_limit = '{MEMORY}'")
    con.execute(f"SET max_temp_directory_size = '{TEMP}'")


def tagged(subjects: int, rows: int) -> str:
    return f"cohort:{subjects}x{rows}"


def built(con, subjects: int, rows: int) -> bool:
    """Whether the database holds this cohort at this size already."""
    (count,) = con.execute(
        "SELECT count(*) FROM imports WHERE file_name = ? AND rows_inserted = ?",
        [tagged(subjects, rows), rows],
    ).fetchone()
    return count == subjects


def build(path: Path, subjects: int, rows: int) -> float | None:
    """Build the cohort into `path` and return the seconds, or None when it is there already."""
    with connect(path) as con:
        migrate(con)
        limit(con)
        if built(con, subjects, rows):
            return None
        for table in ("rejects", "heartbeats", "imports"):
            con.execute(f"DELETE FROM {table}")
        start = perf_counter()
        for n in range(subjects):
            name = f"s{n:03d}-{profile(n)}"
            import_id = create_import(con, name, "hackatime-export", tagged(subjects, rows))
            for low in range(0, rows, CHUNK):
                stop = min(low + CHUNK, rows)
                con.execute(insert_sql(SHAPES[profile(n)], import_id, low, stop, name))
            finish_import(con, import_id, rows, 0, 0)
        con.execute("CHECKPOINT")
        return perf_counter() - start


@pytest.fixture(scope="module", params=NAMES)
def case(request):
    return request.param


@pytest.fixture(scope="module")
def database(case):
    subjects, rows = CASES[case]
    HOME.mkdir(parents=True, exist_ok=True)
    path = HOME / f"cohort-{case}.duckdb"
    free_before = disk_free_gb(HOME)
    seconds = build(path, subjects, rows)
    note = "already built" if seconds is None else f"built in {seconds:,.0f} s"
    print(
        f"[{case} {subjects}x{rows:,}] {note}; file {path.stat().st_size / 1e6:,.0f} MB; "
        f"disk free {free_before:.1f} GB before, {disk_free_gb(HOME):.1f} GB after",
        flush=True,
    )
    return path


@pytest.fixture(scope="module")
def con(database):
    connection = connect(database, read_only=True)
    limit(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="module", params=WORKERS)
def workers(request):
    return request.param


def measured(case: str, stage: str, workers: int, call) -> None:
    subjects, rows = CASES[case]
    result = run_stage(case, subjects * rows, f"{stage}, {workers} workers", call, RUNS)
    record(result, SINK)
    print(f"    {min(result.seconds) / subjects:,.2f} s a subject", flush=True)


def test_the_table_with_every_feature(case, workers, con):
    measured(
        case,
        "cohort table, every feature",
        workers,
        partial(build_cohort_table, con, PARAMS, workers=workers),
    )


def test_the_table_without_features(case, workers, con):
    build = partial(build_cohort_table, con, PARAMS, [], workers=workers)
    measured(case, "cohort table, no features", workers, build)


def test_the_flag_evidence_table(case, workers, con):
    build = partial(build_evidence_table, con, PARAMS, workers=workers)
    measured(case, "flag evidence table", workers, build)
